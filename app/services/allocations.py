from datetime import date
from math import ceil

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.allocation import Allocation
from app.models.property import Bed, Building, Floor, Room
from app.models.resident import ResidentProfile
from app.models.user import User, UserRole
from app.services.notifications import add_notification


class AllocationError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code


def _load_options():
    return (
        joinedload(Allocation.resident).joinedload(ResidentProfile.user),
        joinedload(Allocation.bed).joinedload(Bed.room).joinedload(Room.floor).joinedload(Floor.building),
        joinedload(Allocation.allocator),
    )


def _get_allocation(db: Session, allocation_id: int, *, lock: bool = False) -> Allocation:
    query = select(Allocation).where(Allocation.id == allocation_id)
    if lock:
        query = query.with_for_update()
    allocation = db.scalar(query)
    if allocation is None:
        raise AllocationError("Allocation not found", 404)
    return allocation


def _ensure_resident(db: Session, resident_id: int, *, lock: bool = False) -> ResidentProfile:
    query = select(ResidentProfile).where(ResidentProfile.id == resident_id)
    if lock:
        query = query.with_for_update()
    profile = db.scalar(query)
    if profile is None:
        raise AllocationError("Resident profile not found", 404)
    if profile.status != "Active":
        raise AllocationError("Only active resident profiles can be allocated", 409)
    account = db.get(User, profile.user_id)
    if account is None or account.role != UserRole.RESIDENT or not account.is_active:
        raise AllocationError("Resident profile must belong to an active Resident account", 409)
    return profile


def _lock_bed(db: Session, bed_id: int) -> Bed:
    bed = db.scalar(select(Bed).where(Bed.id == bed_id).with_for_update())
    if bed is None:
        raise AllocationError("Bed not found", 404)
    return bed


def gender_allowed(gender: str, policy: str) -> bool:
    normalized_gender = gender.strip().casefold()
    normalized_policy = policy.strip().casefold()
    male_values = {"male", "man", "m"}
    female_values = {"female", "woman", "f"}
    if normalized_policy == "male":
        return normalized_gender in male_values
    if normalized_policy == "female":
        return normalized_gender in female_values
    if normalized_policy in {"mixed", "unrestricted"}:
        return True
    return False


def _validate_bed(db: Session, bed: Bed, resident: ResidentProfile) -> Room:
    if bed.status != "Available":
        raise AllocationError("Only available beds can be allocated", 409)
    room = db.get(Room, bed.room_id)
    if room is None:
        raise AllocationError("Bed is not linked to a valid room", 409)
    if room.status.casefold() == "under maintenance":
        raise AllocationError("Rooms under maintenance cannot receive allocations", 409)
    if room.capacity <= 0:
        raise AllocationError("Room capacity must be greater than zero", 409)
    bed_count = db.scalar(select(func.count(Bed.id)).where(Bed.room_id == room.id)) or 0
    if bed_count > room.capacity:
        raise AllocationError("Room has more registered beds than its capacity", 409)
    floor = db.get(Floor, room.floor_id)
    if floor is None:
        raise AllocationError("Room is not linked to a valid floor", 409)
    building = db.get(Building, floor.building_id)
    if building is None or building.status != "Active":
        raise AllocationError("Bed must belong to an active building hierarchy", 409)
    if not gender_allowed(resident.gender, room.gender_policy):
        raise AllocationError("Resident gender does not match the room gender policy", 409)
    active = db.scalar(
        select(Allocation.id).where(Allocation.bed_id == bed.id, Allocation.status == "Active").limit(1)
    )
    if active is not None:
        raise AllocationError("Bed already has an active allocation", 409)
    return room


def _format(allocation: Allocation) -> dict:
    room = allocation.bed.room
    floor = room.floor
    building = floor.building
    return {
        "id": allocation.id,
        "resident_id": allocation.resident_id,
        "resident_name": allocation.resident.user.full_name,
        "employee_id": allocation.resident.employee_id,
        "bed_id": allocation.bed_id,
        "building_name": building.name,
        "floor_name": floor.floor_name,
        "room_number": room.room_number,
        "bed_number": allocation.bed.bed_number,
        "check_in_date": allocation.check_in_date,
        "expected_check_out_date": allocation.expected_check_out_date,
        "actual_check_out_date": allocation.actual_check_out_date,
        "status": allocation.status,
        "allocation_notes": allocation.allocation_notes,
        "allocated_by": allocation.allocated_by,
        "allocated_by_name": allocation.allocator.full_name,
        "transferred_from_id": allocation.transferred_from_id,
        "created_at": allocation.created_at,
        "updated_at": allocation.updated_at,
    }


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise AllocationError("Allocation conflicts with an active bed or resident allocation", 409) from error


def _location_text(db: Session, bed_id: int) -> str:
    bed = db.get(Bed, bed_id)
    room = db.get(Room, bed.room_id) if bed else None
    floor = db.get(Floor, room.floor_id) if room else None
    building = db.get(Building, floor.building_id) if floor else None
    if bed is None or room is None or floor is None or building is None:
        return "the assigned accommodation"
    return (
        f"{building.name}, {floor.floor_name}, room {room.room_number}, "
        f"bed {bed.bed_number}"
    )


def _notify_allocation(
    db: Session,
    allocation: Allocation,
    *,
    title: str,
    message: str,
) -> None:
    user_id = db.scalar(
        select(ResidentProfile.user_id).where(
            ResidentProfile.id == allocation.resident_id
        )
    )
    if user_id is not None:
        add_notification(
            db,
            user_id=user_id,
            notification_type="allocation",
            title=title,
            message=message,
            related_entity_type="allocation",
            related_entity_id=allocation.id,
        )


def create_allocation(db: Session, values: dict, allocated_by: int) -> dict:
    try:
        resident = _ensure_resident(db, values["resident_id"], lock=True)
        bed = _lock_bed(db, values["bed_id"])
        _validate_bed(db, bed, resident)
        active_for_resident = db.scalar(
            select(Allocation.id).where(
                Allocation.resident_id == resident.id, Allocation.status == "Active"
            ).limit(1)
        )
        if active_for_resident is not None:
            raise AllocationError("Resident already has an active allocation", 409)
        allocation = Allocation(**values, allocated_by=allocated_by, status="Active")
        bed.status = "Occupied"
        db.add(allocation)
        db.flush()
        _notify_allocation(
            db,
            allocation,
            title=(
                "Check-in recorded"
                if allocation.check_in_date <= date.today()
                else "New accommodation allocation"
            ),
            message=(
                f"Your accommodation is {_location_text(db, bed.id)}. "
                f"Check-in date: {allocation.check_in_date}; expected check-out: "
                f"{allocation.expected_check_out_date}."
            ),
        )
        _commit(db)
        return _format(_get_allocation(db, allocation.id))
    except Exception:
        db.rollback()
        raise


def update_allocation(db: Session, allocation_id: int, values: dict) -> dict:
    try:
        allocation = _get_allocation(db, allocation_id, lock=True)
        if allocation.status != "Active":
            raise AllocationError("Only active allocations can be updated", 409)
        changed = (
            "expected_check_out_date" in values
            and values["expected_check_out_date"] is not None
            and values["expected_check_out_date"] != allocation.expected_check_out_date
        ) or (
            "allocation_notes" in values
            and values["allocation_notes"] != allocation.allocation_notes
        )
        if "expected_check_out_date" in values and values["expected_check_out_date"] is not None:
            if values["expected_check_out_date"] < allocation.check_in_date:
                raise AllocationError("Expected check-out cannot be earlier than check-in", 422)
            allocation.expected_check_out_date = values["expected_check_out_date"]
        if "allocation_notes" in values:
            allocation.allocation_notes = values["allocation_notes"]
        if changed:
            _notify_allocation(
                db,
                allocation,
                title="Allocation updated",
                message=(
                    f"Your allocation at {_location_text(db, allocation.bed_id)} was updated. "
                    f"Expected check-out: {allocation.expected_check_out_date}."
                ),
            )
        _commit(db)
        return _format(_get_allocation(db, allocation_id))
    except Exception:
        db.rollback()
        raise


def checkout_allocation(db: Session, allocation_id: int, actual_date: date, notes: str | None) -> dict:
    try:
        allocation = _get_allocation(db, allocation_id, lock=True)
        if allocation.status != "Active":
            raise AllocationError("Only active allocations can be checked out", 409)
        if actual_date < allocation.check_in_date:
            raise AllocationError("Check-out date cannot be earlier than check-in", 422)
        bed = _lock_bed(db, allocation.bed_id)
        allocation.status = "Completed"
        allocation.actual_check_out_date = actual_date
        if notes:
            allocation.allocation_notes = f"{allocation.allocation_notes or ''}\n{notes}".strip()
        bed.status = "Available"
        _notify_allocation(
            db,
            allocation,
            title="Check-out recorded",
            message=(
                f"Your check-out from {_location_text(db, bed.id)} was recorded "
                f"for {actual_date}."
            ),
        )
        _commit(db)
        return _format(_get_allocation(db, allocation_id))
    except Exception:
        db.rollback()
        raise


def transfer_allocation(db: Session, allocation_id: int, values: dict, allocated_by: int) -> dict:
    try:
        previous = _get_allocation(db, allocation_id, lock=True)
        if previous.status != "Active":
            raise AllocationError("Only active allocations can be transferred", 409)
        if values["new_bed_id"] == previous.bed_id:
            raise AllocationError("Choose a different bed for the transfer", 422)
        if values["check_in_date"] < previous.check_in_date:
            raise AllocationError("Transfer date cannot be earlier than the current check-in", 422)

        resident = _ensure_resident(db, previous.resident_id, lock=True)
        locked_beds = {
            bed_id: _lock_bed(db, bed_id)
            for bed_id in sorted({previous.bed_id, values["new_bed_id"]})
        }
        old_bed = locked_beds[previous.bed_id]
        new_bed = locked_beds[values["new_bed_id"]]
        _validate_bed(db, new_bed, resident)

        previous.status = "Completed"
        previous.actual_check_out_date = values["check_in_date"]
        old_bed.status = "Available"
        new_bed.status = "Occupied"
        replacement = Allocation(
            resident_id=previous.resident_id,
            bed_id=new_bed.id,
            check_in_date=values["check_in_date"],
            expected_check_out_date=values["expected_check_out_date"],
            actual_check_out_date=None,
            status="Active",
            allocation_notes=values.get("allocation_notes"),
            allocated_by=allocated_by,
            transferred_from_id=previous.id,
        )
        db.add(replacement)
        db.flush()
        _notify_allocation(
            db,
            replacement,
            title="Accommodation transfer completed",
            message=(
                f"Your accommodation was transferred to "
                f"{_location_text(db, new_bed.id)} effective "
                f"{replacement.check_in_date}."
            ),
        )
        _commit(db)
        return _format(_get_allocation(db, replacement.id))
    except Exception:
        db.rollback()
        raise


def cancel_allocation(db: Session, allocation_id: int) -> dict:
    try:
        allocation = _get_allocation(db, allocation_id, lock=True)
        if allocation.status != "Active":
            raise AllocationError("Only active allocations can be cancelled", 409)
        bed = _lock_bed(db, allocation.bed_id)
        cancellation_date = date.today()
        if cancellation_date < allocation.check_in_date:
            raise AllocationError("An allocation cannot be cancelled before its check-in date", 422)
        allocation.status = "Cancelled"
        allocation.actual_check_out_date = cancellation_date
        bed.status = "Available"
        _notify_allocation(
            db,
            allocation,
            title="Allocation cancelled",
            message=(
                f"Your allocation at {_location_text(db, bed.id)} was cancelled "
                f"effective {cancellation_date}. The bed is now available."
            ),
        )
        _commit(db)
        return _format(_get_allocation(db, allocation_id))
    except Exception:
        db.rollback()
        raise


def _allocation_query():
    return (
        select(Allocation)
        .join(ResidentProfile, Allocation.resident_id == ResidentProfile.id)
        .join(Bed, Allocation.bed_id == Bed.id)
        .join(Room, Bed.room_id == Room.id)
        .join(Floor, Room.floor_id == Floor.id)
        .join(Building, Floor.building_id == Building.id)
        .options(*_load_options())
    )


def list_allocations(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    building_id: int | None = None,
    floor_id: int | None = None,
    room_id: int | None = None,
    resident_id: int | None = None,
    status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    own_resident_id: int | None = None,
    allowed_building_ids: list[int] | None = None,
) -> dict:
    query = _allocation_query()
    if building_id is not None:
        query = query.where(Building.id == building_id)
    if floor_id is not None:
        query = query.where(Floor.id == floor_id)
    if room_id is not None:
        query = query.where(Room.id == room_id)
    if resident_id is not None:
        query = query.where(Allocation.resident_id == resident_id)
    if status is not None:
        query = query.where(Allocation.status == status)
    if date_from is not None:
        query = query.where(Allocation.check_in_date >= date_from)
    if date_to is not None:
        query = query.where(Allocation.check_in_date <= date_to)
    if own_resident_id is not None:
        query = query.where(Allocation.resident_id == own_resident_id)
    if allowed_building_ids is not None:
        query = query.where(Building.id.in_(allowed_building_ids))

    count_query = select(func.count()).select_from(query.order_by(None).subquery())
    total = db.scalar(count_query) or 0
    items = db.scalars(
        query.order_by(Allocation.check_in_date.desc(), Allocation.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).unique().all()
    return {
        "items": [_format(item) for item in items],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": ceil(total / page_size) if total else 0,
    }


def get_allocation(db: Session, allocation_id: int) -> dict:
    return _format(_get_allocation(db, allocation_id))


def resident_history(db: Session, resident_id: int, allowed_building_ids: list[int] | None = None) -> list[dict]:
    query = _allocation_query().where(Allocation.resident_id == resident_id)
    if allowed_building_ids is not None:
        query = query.where(Building.id.in_(allowed_building_ids))
    query = query.order_by(
        Allocation.check_in_date.desc(), Allocation.id.desc()
    )
    return [_format(item) for item in db.scalars(query).unique().all()]


def available_beds(
    db: Session,
    *,
    resident_id: int | None = None,
    building_id: int | None = None,
    floor_id: int | None = None,
    room_id: int | None = None,
    search: str | None = None,
    allowed_building_ids: list[int] | None = None,
) -> list[dict]:
    resident = _ensure_resident(db, resident_id) if resident_id is not None else None
    active_alloc = select(Allocation.id).where(
        Allocation.bed_id == Bed.id, Allocation.status == "Active"
    ).exists()
    room_bed_count = select(func.count(Bed.id)).where(Bed.room_id == Room.id).correlate(Room).scalar_subquery()
    query = (
        select(Bed, Room, Floor, Building)
        .join(Room, Bed.room_id == Room.id)
        .join(Floor, Room.floor_id == Floor.id)
        .join(Building, Floor.building_id == Building.id)
        .where(
            Bed.status == "Available",
            Room.status != "Under Maintenance",
            Room.capacity > 0,
            room_bed_count <= Room.capacity,
            Building.status == "Active",
            ~active_alloc,
        )
    )
    if building_id is not None:
        query = query.where(Building.id == building_id)
    if floor_id is not None:
        query = query.where(Floor.id == floor_id)
    if room_id is not None:
        query = query.where(Room.id == room_id)
    if allowed_building_ids is not None:
        query = query.where(Building.id.in_(allowed_building_ids))
    if search:
        term = f"%{search.strip()}%"
        query = query.where(
            Bed.bed_number.ilike(term)
            | Room.room_number.ilike(term)
            | Building.name.ilike(term)
            | Floor.floor_name.ilike(term)
        )
    rows = db.execute(query.order_by(Building.name, Floor.floor_number, Room.room_number, Bed.bed_number)).all()
    result = []
    for bed, room, floor, building in rows:
        if room.status.casefold() == "under maintenance":
            continue
        if room.gender_policy.strip().casefold() not in {"male", "female", "mixed", "unrestricted"}:
            continue
        if resident is not None and not gender_allowed(resident.gender, room.gender_policy):
            continue
        result.append({
            "bed_id": bed.id,
            "bed_number": bed.bed_number,
            "room_id": room.id,
            "room_number": room.room_number,
            "room_type": room.room_type,
            "floor_id": floor.id,
            "floor_name": floor.floor_name,
            "building_id": building.id,
            "building_name": building.name,
            "capacity": room.capacity,
        })
    return result
