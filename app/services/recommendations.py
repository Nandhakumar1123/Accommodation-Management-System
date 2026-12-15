from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, aliased, joinedload

from app.models.allocation import Allocation
from app.models.billing import BuildingBillingAssignment, RentConfiguration
from app.models.maintenance import MaintenanceRequest
from app.models.property import Bed, Building, Floor, Room
from app.models.resident import ResidentProfile
from app.models.user import User, UserRole
from app.services.allocations import gender_allowed

RECOMMENDATION_WEIGHTS = {
    "building": 30,
    "room_type": 20,
    "budget": 20,
    "occupancy": 15,
    "amenities": 15,
}
ACTIVE_MAINTENANCE_STATUSES = ("Open", "Assigned", "In Progress")
VALID_ROOM_STATUSES = ("Available", "Occupied")


class RecommendationError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code


def assigned_building_ids(db: Session, manager_id: int) -> list[int]:
    return list(
        db.scalars(
            select(BuildingBillingAssignment.building_id)
            .where(BuildingBillingAssignment.manager_id == manager_id)
            .order_by(BuildingBillingAssignment.building_id)
        ).all()
    )


def resident_has_assigned_building(
    db: Session, resident_id: int, building_ids: list[int]
) -> bool:
    if not building_ids:
        return False
    return (
        db.scalar(
            select(Allocation.id)
            .join(Bed, Allocation.bed_id == Bed.id)
            .join(Room, Bed.room_id == Room.id)
            .join(Floor, Room.floor_id == Floor.id)
            .where(
                Allocation.resident_id == resident_id,
                Floor.building_id.in_(building_ids),
            )
            .limit(1)
        )
        is not None
    )


def list_recommendation_residents(
    db: Session,
    *,
    allowed_building_ids: list[int] | None,
    building_id: int | None = None,
) -> list[dict]:
    query = (
        select(ResidentProfile, User)
        .join(User, ResidentProfile.user_id == User.id)
        .where(
            ResidentProfile.status == "Active",
            User.role == UserRole.RESIDENT,
            User.is_active.is_(True),
        )
    )
    if allowed_building_ids is not None and building_id is None:
        if not allowed_building_ids:
            return []
        resident_in_scope = (
            select(Allocation.id)
            .join(Bed, Allocation.bed_id == Bed.id)
            .join(Room, Bed.room_id == Room.id)
            .join(Floor, Room.floor_id == Floor.id)
            .where(
                Allocation.resident_id == ResidentProfile.id,
                Floor.building_id.in_(allowed_building_ids),
            )
            .exists()
        )
        query = query.where(resident_in_scope)
    residents = db.execute(
        query.order_by(ResidentProfile.employee_id, ResidentProfile.id)
    ).all()
    return [
        {
            "id": profile.id,
            "employee_id": profile.employee_id,
            "full_name": user.full_name,
        }
        for profile, user in residents
    ]


def _resident(db: Session, resident_id: int) -> ResidentProfile:
    resident = db.scalar(
        select(ResidentProfile)
        .options(joinedload(ResidentProfile.user))
        .where(ResidentProfile.id == resident_id)
    )
    if resident is None:
        raise RecommendationError("Resident profile not found", 404)
    if resident.status != "Active":
        raise RecommendationError("Only active residents can receive bed recommendations", 409)
    if (
        resident.user is None
        or resident.user.role != UserRole.RESIDENT
        or not resident.user.is_active
    ):
        raise RecommendationError("Resident must have an active Resident account", 409)
    return resident


def _rent_configuration(
    db: Session, building_id: int, room_type: str, effective_date: date
) -> RentConfiguration | None:
    candidates = db.scalars(
        select(RentConfiguration)
        .where(
            RentConfiguration.building_id == building_id,
            or_(RentConfiguration.room_type == room_type, RentConfiguration.room_type.is_(None)),
            RentConfiguration.is_active.is_(True),
            RentConfiguration.effective_from <= effective_date,
            or_(
                RentConfiguration.effective_until.is_(None),
                RentConfiguration.effective_until >= effective_date,
            ),
        )
        .order_by(RentConfiguration.effective_from.desc(), RentConfiguration.id.desc())
    ).all()
    return next((item for item in candidates if item.room_type == room_type), None) or next(
        (item for item in candidates if item.room_type is None), None
    )


def _recommendation_score(
    *,
    building: Building,
    room: Room,
    occupied_beds: int,
    monthly_rent: Decimal | None,
    preferences: dict,
) -> dict:
    points_possible = RECOMMENDATION_WEIGHTS["occupancy"]
    occupancy_points = (
        RECOMMENDATION_WEIGHTS["occupancy"]
        * (room.capacity - occupied_beds)
        // room.capacity
    )
    points_awarded = occupancy_points
    explanation = [
        f"Available bed in a {room.capacity}-capacity room with {occupied_beds} active occupant(s); occupancy suitability {occupancy_points}/{RECOMMENDATION_WEIGHTS['occupancy']}."
    ]
    mismatches: list[str] = []
    breakdown = [
        {
            "criterion": "occupancy",
            "points_awarded": occupancy_points,
            "points_possible": RECOMMENDATION_WEIGHTS["occupancy"],
            "explanation": explanation[0],
        }
    ]

    def add_preference(
        criterion: str,
        matched: bool,
        match_explanation: str,
        mismatch_explanation: str,
    ) -> None:
        nonlocal points_awarded, points_possible
        weight = RECOMMENDATION_WEIGHTS[criterion]
        points_possible += weight
        earned = weight if matched else 0
        points_awarded += earned
        detail = match_explanation if matched else mismatch_explanation
        breakdown.append(
            {
                "criterion": criterion,
                "points_awarded": earned,
                "points_possible": weight,
                "explanation": detail,
            }
        )
        if matched:
            explanation.append(detail)
        else:
            mismatches.append(detail)

    preferred_building_id = preferences.get("preferred_building_id")
    if preferred_building_id is not None:
        matched = building.id == preferred_building_id
        add_preference(
            "building",
            matched,
            f"Preferred building matched: {building.name}.",
            f"Building {building.name} does not match preferred building #{preferred_building_id}.",
        )

    preferred_room_type = preferences.get("preferred_room_type")
    if preferred_room_type:
        matched = room.room_type == preferred_room_type
        add_preference(
            "room_type",
            matched,
            f"Preferred room type matched: {room.room_type}.",
            f"Room type {room.room_type} does not match preferred room type {preferred_room_type}.",
        )

    budget = preferences.get("monthly_budget")
    if budget is not None:
        matched = monthly_rent is not None and monthly_rent <= budget
        rent_text = "No effective rent is configured" if monthly_rent is None else f"Monthly rent is {monthly_rent:.2f}"
        add_preference(
            "budget",
            matched,
            f"{rent_text}, within the monthly budget of {budget:.2f}.",
            (
                f"{rent_text}; exceeds the monthly budget of {budget:.2f}."
                if monthly_rent is not None
                else f"{rent_text} for the selected check-in date."
            ),
        )

    amenities = preferences.get("preferred_amenities") or []
    if amenities:
        room_amenities = {item.casefold() for item in room.amenities or []}
        matched_amenities = [item for item in amenities if item.casefold() in room_amenities]
        weight = RECOMMENDATION_WEIGHTS["amenities"]
        earned = weight * len(matched_amenities) // len(amenities)
        points_possible += weight
        points_awarded += earned
        detail = (
            f"Matches {len(matched_amenities)} of {len(amenities)} preferred amenity/amenities."
        )
        breakdown.append(
            {
                "criterion": "amenities",
                "points_awarded": earned,
                "points_possible": weight,
                "explanation": detail,
            }
        )
        if matched_amenities:
            explanation.append(detail)
        missing = [item for item in amenities if item.casefold() not in room_amenities]
        if missing:
            mismatches.append(f"Missing preferred amenities: {', '.join(missing)}.")

    score = int(
        (Decimal(points_awarded) * Decimal(100) / Decimal(points_possible)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
    return {
        "score": score,
        "explanation": explanation,
        "preference_mismatches": mismatches,
        "score_breakdown": breakdown,
    }


def recommend_beds(
    db: Session,
    *,
    resident_id: int,
    preferences: dict | None = None,
    allowed_building_ids: list[int] | None = None,
) -> dict:
    preferences = preferences or {}
    resident = _resident(db, resident_id)
    check_in_date = preferences.get("check_in_date") or date.today()

    active_allocation = db.scalar(
        select(Allocation.id)
        .where(Allocation.resident_id == resident.id, Allocation.status == "Active")
        .limit(1)
    )
    if active_allocation is not None:
        return {
            "resident_id": resident.id,
            "check_in_date": check_in_date,
            "recommendations": [],
            "message": "Resident already has an active allocation; complete check-out before requesting a new allocation recommendation.",
        }

    if allowed_building_ids is not None and not allowed_building_ids:
        return {
            "resident_id": resident.id,
            "check_in_date": check_in_date,
            "recommendations": [],
            "message": "No assigned buildings currently have eligible beds.",
        }

    ActiveBed = aliased(Bed)
    active_occupants = (
        select(func.count(Allocation.id))
        .join(ActiveBed, Allocation.bed_id == ActiveBed.id)
        .where(Allocation.status == "Active", ActiveBed.room_id == Room.id)
        .correlate(Room)
        .scalar_subquery()
    )
    room_bed_count = (
        select(func.count(Bed.id))
        .where(Bed.room_id == Room.id)
        .correlate(Room)
        .scalar_subquery()
    )
    active_bed_allocation = (
        select(Allocation.id)
        .where(Allocation.bed_id == Bed.id, Allocation.status == "Active")
        .exists()
    )
    date_overlap = (
        select(Allocation.id)
        .where(
            Allocation.bed_id == Bed.id,
            Allocation.status == "Completed",
            Allocation.check_in_date <= check_in_date,
            Allocation.actual_check_out_date >= check_in_date,
        )
        .exists()
    )
    open_maintenance = (
        select(MaintenanceRequest.id)
        .where(
            MaintenanceRequest.status.in_(ACTIVE_MAINTENANCE_STATUSES),
            or_(
                MaintenanceRequest.bed_id == Bed.id,
                MaintenanceRequest.room_id == Room.id,
                and_(
                    MaintenanceRequest.building_id == Building.id,
                    MaintenanceRequest.room_id.is_(None),
                    MaintenanceRequest.bed_id.is_(None),
                ),
            ),
        )
        .exists()
    )
    query = (
        select(Bed, Room, Floor, Building, active_occupants.label("occupied_beds"))
        .join(Room, Bed.room_id == Room.id)
        .join(Floor, Room.floor_id == Floor.id)
        .join(Building, Floor.building_id == Building.id)
        .where(
            Bed.status == "Available",
            Room.status.in_(VALID_ROOM_STATUSES),
            Building.status == "Active",
            Room.capacity > 0,
            room_bed_count <= Room.capacity,
            active_occupants < Room.capacity,
            ~active_bed_allocation,
            ~date_overlap,
            ~open_maintenance,
        )
    )
    if allowed_building_ids is not None:
        query = query.where(Building.id.in_(allowed_building_ids))
    rows = db.execute(
        query.order_by(Building.name, Floor.floor_number, Room.room_number, Bed.bed_number)
    ).all()
    recommendations = []
    for bed, room, floor, building, occupied_beds in rows:
        if not gender_allowed(resident.gender, room.gender_policy):
            continue
        rent_config = _rent_configuration(
            db, building.id, room.room_type, check_in_date
        )
        monthly_rent = rent_config.monthly_rent if rent_config is not None else None
        score = _recommendation_score(
            building=building,
            room=room,
            occupied_beds=occupied_beds,
            monthly_rent=monthly_rent,
            preferences=preferences,
        )
        recommendations.append(
            {
                "bed_id": bed.id,
                "bed_number": bed.bed_number,
                "building_id": building.id,
                "building_name": building.name,
                "floor_id": floor.id,
                "floor_name": floor.floor_name,
                "floor_number": floor.floor_number,
                "room_id": room.id,
                "room_number": room.room_number,
                "room_type": room.room_type,
                "capacity": room.capacity,
                "occupied_beds": occupied_beds,
                "monthly_rent": monthly_rent,
                **score,
            }
        )

    recommendations.sort(
        key=lambda item: (
            -item["score"],
            item["monthly_rent"] is None,
            item["monthly_rent"] or Decimal("0"),
            item["building_name"].casefold(),
            item["floor_number"],
            item["room_number"].casefold(),
            item["bed_number"].casefold(),
        )
    )
    return {
        "resident_id": resident.id,
        "check_in_date": check_in_date,
        "recommendations": recommendations,
        "message": None if recommendations else "No beds currently meet the availability, maintenance, capacity, and accommodation-policy requirements.",
    }
