import re
from datetime import date
from decimal import Decimal
from math import ceil

from sqlalchemy import and_, case, distinct, func, literal, or_, select
from sqlalchemy.orm import Session, aliased
from pydantic import ValidationError

from app.models.allocation import Allocation
from app.models.billing import RentConfiguration
from app.models.maintenance import MaintenanceRequest
from app.models.property import Bed, Building, Floor, Room
from app.models.resident import ResidentProfile
from app.models.user import User, UserRole
from app.schemas.search import (
    NaturalLanguageSearchRequest,
    SearchFilters,
)
from app.services import billing, maintenance

SQL_COMMAND_PATTERN = re.compile(
    r"(;|--|/\*|\*/|\b(?:union\s+(?:all\s+)?select|drop\s+(?:table|database)|"
    r"delete\s+from|insert\s+into|update\s+\w+\s+set|alter\s+table|exec(?:ute)?\s*\())",
    re.IGNORECASE,
)
ROOM_TYPE_PATTERNS = (
    (re.compile(r"\bsingle(?:[\s-]+sharing)?\b", re.IGNORECASE), "Single"),
    (re.compile(r"\bdouble(?:[\s-]+sharing)?\b", re.IGNORECASE), "Double"),
    (re.compile(r"\btriple(?:[\s-]+sharing)?\b", re.IGNORECASE), "Triple"),
    (re.compile(r"\bshared\b", re.IGNORECASE), "Shared"),
)
BUILDING_STOP_WORDS = (
    "under|below|up to|less than|with|for|over|above|more than|where|having|"
    "status|female|male|available|vacant|occupied|room|bed|rent|"
    "between|after|before|since|from|assigned"
)


class NaturalLanguageSearchError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code


def _extract_building_name(text: str) -> str | None:
    match = re.search(
        rf"\b(?:in|at)\s+(?:building\s+)?"
        rf"(?P<name>[a-z0-9][a-z0-9 .&'-]{{0,79}}?)"
        rf"(?=\s+\b(?:{BUILDING_STOP_WORDS})\b|$)",
        text,
        re.IGNORECASE,
    )
    if match is None:
        return None
    value = match.group("name").strip(" .")
    return value or None


def _extract_dates(text: str) -> tuple[date | None, date | None]:
    between = re.search(
        r"\bbetween\s+(\d{4}-\d{2}-\d{2})\s+and\s+(\d{4}-\d{2}-\d{2})\b",
        text,
        re.IGNORECASE,
    )
    start_text = None
    end_text = None
    if between:
        start_text, end_text = between.groups()
    else:
        start = re.search(
            r"\b(?:after|since|from)\s+(\d{4}-\d{2}-\d{2})\b",
            text,
            re.IGNORECASE,
        )
        end = re.search(
            r"\b(?:before|until|to)\s+(\d{4}-\d{2}-\d{2})\b",
            text,
            re.IGNORECASE,
        )
        start_text = start.group(1) if start else None
        end_text = end.group(1) if end else None
    try:
        return (
            date.fromisoformat(start_text) if start_text else None,
            date.fromisoformat(end_text) if end_text else None,
        )
    except ValueError as error:
        raise NaturalLanguageSearchError(
            "Use valid ISO dates such as 2026-12-01 in date filters.", 422
        ) from error


def _intent_from_text(text: str) -> tuple[str, str | None]:
    if SQL_COMMAND_PATTERN.search(text):
        return "unsupported", "Command-like SQL syntax is not accepted. Use plain-language search terms."

    maintenance_query = bool(re.search(r"\bmaintenance\b|\brepair requests?\b", text))
    occupancy_query = bool(re.search(r"\boccupanc(?:y|ies)\b", text))
    billing_query = bool(
        re.search(r"\b(?:billing|bills?|charges?|rent|payments?|unpaid|overdue|outstanding)\b", text)
    )
    bed_query = bool(
        re.search(r"\b(?:beds?|vacant|available|free)\b", text)
        or (
            re.search(r"\brooms?\b", text)
            and any(pattern.search(text) for pattern, _ in ROOM_TYPE_PATTERNS)
        )
    )
    resident_query = bool(re.search(r"\b(?:resident|residents|allocation|allocations)\b", text))

    targets = sum((maintenance_query, occupancy_query, billing_query, bed_query))
    if re.search(r"\b(?:and|also)\b", text) and targets > 1:
        return "unsupported", "That query combines multiple search types. Please search one topic at a time."
    if maintenance_query:
        return "maintenance_requests", None
    if occupancy_query:
        return "building_occupancy", None
    if billing_query:
        return "outstanding_billing", None
    if bed_query:
        return "available_beds", None
    if resident_query:
        return "residents", None
    return "unsupported", (
        "I couldn't identify a supported search. Try available beds, building or room occupancy, "
        "residents, maintenance requests, or outstanding charges."
    )


def parse_natural_language_query(query: str) -> tuple[str, SearchFilters, str | None]:
    text = " ".join(query.split())
    intent, parse_message = _intent_from_text(text)
    if intent == "unsupported":
        return intent, SearchFilters(), parse_message

    values: dict = {}
    building_name = _extract_building_name(text)
    if building_name:
        values["building_name"] = building_name

    for pattern, room_type in ROOM_TYPE_PATTERNS:
        if pattern.search(text):
            values["room_type"] = room_type
            break

    if re.search(r"\b(?:female|women|woman)\b", text, re.IGNORECASE):
        values["gender_preference"] = "Female"
    elif re.search(r"\b(?:male|men|man)\b", text, re.IGNORECASE):
        values["gender_preference"] = "Male"

    if re.search(r"\b(?:available|vacant|free|empty)\s+(?:beds?|rooms?)\b", text, re.IGNORECASE):
        values["bed_availability"] = "Available"
    elif re.search(r"\boccupied\s+beds?\b", text, re.IGNORECASE):
        values["bed_availability"] = "Occupied"

    budget = re.search(
        r"\b(?:under|below|less than|up to|budget(?:\s+of)?|maximum(?:\s+budget)?(?:\s+of)?)"
        r"\s*(?:₹|INR\s*|Rs\.?\s*)?([\d,]+(?:\.\d{1,2})?)(?!\s*%)",
        text,
        re.IGNORECASE,
    )
    if budget:
        values["rent_limit"] = Decimal(budget.group(1).replace(",", ""))

    occupancy = re.search(
        r"\b(?:more than|over|greater than|above|at least|under|below|less than)?"
        r"\s*(\d{1,3})\s*%\s*(?:room|building)?\s*occupanc",
        text,
        re.IGNORECASE,
    )
    if occupancy:
        values["occupancy_percentage"] = int(occupancy.group(1))
        modifier = (occupancy.group(0) or "").casefold()
        if re.search(r"\b(?:more than|over|greater than|above)\b", modifier):
            values["occupancy_comparison"] = "gt"
        elif re.search(r"\b(?:at least)\b", modifier):
            values["occupancy_comparison"] = "gte"
        elif re.search(r"\b(?:under|below|less than)\b", modifier):
            values["occupancy_comparison"] = "lt"
        else:
            values["occupancy_comparison"] = "gte"
    if re.search(r"\boccupanc(?:y|ies)\b", text, re.IGNORECASE):
        values["occupancy_scope"] = (
            "room" if re.search(r"\brooms?\b", text, re.IGNORECASE) else "building"
        )
        values["highest_occupancy"] = bool(
            re.search(r"\b(?:highest|most|top)\b", text, re.IGNORECASE)
        )

    if intent == "maintenance_requests":
        maintenance_statuses = (
            (r"\b(?:pending|open)\b", "Open"),
            (r"\bin[\s-]+progress\b", "In Progress"),
            (r"\bassigned\b", "Assigned"),
            (r"\bresolved\b", "Resolved"),
            (r"\bclosed\b", "Closed"),
        )
        for pattern, status_value in maintenance_statuses:
            if re.search(pattern, text, re.IGNORECASE):
                values["maintenance_status"] = status_value
                break
        assigned = re.search(
            r"\bassigned\s+to\s+(?:manager\s+)?"
            r"(?P<name>[a-z][a-z .'-]{0,79}?)"
            r"(?=\s+\b(?:in|with|for|between|after|before|status)\b|$)",
            text,
            re.IGNORECASE,
        )
        if assigned:
            manager_name = assigned.group("name").strip()
            if manager_name.casefold() not in {
                "a manager",
                "any manager",
                "a particular manager",
                "a specific manager",
                "some manager",
            }:
                values["assigned_manager"] = manager_name

    if intent == "outstanding_billing":
        for pattern, status_value in (
            (r"\bunpaid\b", "unpaid"),
            (r"\boverdue\b", "Overdue"),
            (r"\bpartially\s+paid\b", "Partially Paid"),
            (r"\bpending\b", "Pending"),
            (r"\bfailed\b", "Failed"),
            (r"\bcompleted\b", "Completed"),
            (r"\bpaid\b", "Paid"),
        ):
            if re.search(pattern, text, re.IGNORECASE):
                values["billing_status"] = status_value
                break
        for pattern, charge_type in (
            (r"\brent\b", "Rent"),
            (r"\belectricity\b", "Electricity"),
            (r"\bwater\b", "Water"),
            (r"\bmaintenance\s+charges?\b", "Maintenance"),
        ):
            if re.search(pattern, text, re.IGNORECASE):
                values["charge_type"] = charge_type
                break
        payment_status_search = (
            values.get("billing_status") in {"Pending", "Failed", "Completed"}
            and re.search(r"\bpayments?\b", text, re.IGNORECASE)
        )
        values["billing_record_type"] = "payment" if payment_status_search else "charge"

    if intent == "residents":
        for pattern, status_value in (
            (r"\bactive\s+residents?\b|\bresident\s+status\s+(?:is\s+)?active\b", "Active"),
            (r"\binactive\s+residents?\b|\bresident\s+status\s+(?:is\s+)?inactive\b", "Inactive"),
            (r"\bon[\s-]+leave\s+residents?\b", "On Leave"),
        ):
            if re.search(pattern, text, re.IGNORECASE):
                values["resident_status"] = status_value
                break
        for pattern, status_value in (
            (r"\bactive\s+allocations?\b", "Active"),
            (r"\bcompleted\s+allocations?\b", "Completed"),
            (r"\bcancelled\s+allocations?\b", "Cancelled"),
        ):
            if re.search(pattern, text, re.IGNORECASE):
                values["allocation_status"] = status_value
                break

    date_from, date_to = _extract_dates(text)
    if date_from:
        values["date_from"] = date_from
    if date_to:
        values["date_to"] = date_to

    try:
        filters = SearchFilters.model_validate(values)
    except ValidationError as error:
        raise NaturalLanguageSearchError(
            "One or more extracted search filters are outside the supported range.", 422
        ) from error
    return intent, filters, None


def _paged_response(
    request: NaturalLanguageSearchRequest,
    intent: str,
    filters: SearchFilters,
    explanation: str,
    results: list[dict],
    total: int,
) -> dict:
    return {
        "original_query": request.query,
        "intent": intent,
        "filters": filters,
        "explanation": explanation,
        "results": results,
        "result_count": total,
        "results_returned": len(results),
        "page": request.page,
        "page_size": request.page_size,
        "pages": ceil(total / request.page_size) if total else 0,
    }


def _database_page(db: Session, query, page: int, page_size: int):
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    rows = db.execute(
        query.offset((page - 1) * page_size).limit(page_size)
    ).all()
    return rows, total


def _resolve_building(
    db: Session,
    building_name: str | None,
    allowed_building_ids: list[int] | None,
) -> int | None:
    if not building_name:
        return None
    query = select(Building.id).where(func.lower(Building.name) == building_name.casefold())
    if allowed_building_ids is not None:
        query = query.where(Building.id.in_(allowed_building_ids))
    return db.scalar(query)


def _search_beds(
    db: Session,
    request: NaturalLanguageSearchRequest,
    filters: SearchFilters,
    *,
    building_id: int | None,
    allowed_building_ids: list[int] | None,
):
    active_allocation = (
        select(Allocation.id)
        .where(Allocation.bed_id == Bed.id, Allocation.status == "Active")
        .exists()
    )
    bed_count = (
        select(func.count(Bed.id))
        .where(Bed.room_id == Room.id)
        .correlate(Room)
        .scalar_subquery()
    )
    OccupiedBed = aliased(Bed)
    active_occupants = (
        select(func.count(Allocation.id))
        .join(OccupiedBed, Allocation.bed_id == OccupiedBed.id)
        .where(Allocation.status == "Active", OccupiedBed.room_id == Room.id)
        .correlate(Room)
        .scalar_subquery()
    )
    effective_date = date.today()
    exact_rate = aliased(RentConfiguration)
    fallback_rate = aliased(RentConfiguration)
    rate = func.coalesce(exact_rate.monthly_rent, fallback_rate.monthly_rent)
    query = (
        select(
            Bed.id.label("bed_id"),
            Bed.bed_number,
            Building.id.label("building_id"),
            Building.name.label("building_name"),
            Floor.floor_name,
            Room.id.label("room_id"),
            Room.room_number,
            Room.room_type,
            Room.capacity,
            active_occupants.label("occupied_beds"),
            rate.label("monthly_rent"),
        )
        .join(Room, Bed.room_id == Room.id)
        .join(Floor, Room.floor_id == Floor.id)
        .join(Building, Floor.building_id == Building.id)
        .outerjoin(
            exact_rate,
            and_(
                exact_rate.building_id == Building.id,
                exact_rate.room_type == Room.room_type,
                exact_rate.is_active.is_(True),
                exact_rate.effective_from <= effective_date,
                or_(
                    exact_rate.effective_until.is_(None),
                    exact_rate.effective_until >= effective_date,
                ),
            ),
        )
        .outerjoin(
            fallback_rate,
            and_(
                fallback_rate.building_id == Building.id,
                fallback_rate.room_type.is_(None),
                fallback_rate.is_active.is_(True),
                fallback_rate.effective_from <= effective_date,
                or_(
                    fallback_rate.effective_until.is_(None),
                    fallback_rate.effective_until >= effective_date,
                ),
            ),
        )
        .where(
            Building.status == "Active",
            Room.status.in_(("Available", "Occupied", "Reserved")),
            Room.capacity > 0,
            bed_count <= Room.capacity,
            func.lower(Room.gender_policy).in_(("male", "female", "mixed", "unrestricted")),
        )
    )
    if filters.bed_availability == "Occupied":
        query = query.where(or_(Bed.status == "Occupied", active_allocation))
    else:
        query = query.where(
            Bed.status == "Available",
            ~active_allocation,
            active_occupants < Room.capacity,
        )
        open_maintenance = (
            select(MaintenanceRequest.id)
            .where(
                MaintenanceRequest.status.in_(("Open", "Assigned", "In Progress")),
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
        query = query.where(~open_maintenance)
        if filters.date_from or filters.date_to:
            first_day = filters.date_from or filters.date_to
            last_day = filters.date_to or filters.date_from
            historical_overlap = (
                select(Allocation.id)
                .where(
                    Allocation.bed_id == Bed.id,
                    Allocation.status == "Completed",
                    Allocation.check_in_date <= last_day,
                    Allocation.actual_check_out_date >= first_day,
                )
                .exists()
            )
            query = query.where(~historical_overlap)
    if building_id is not None:
        query = query.where(Building.id == building_id)
    if allowed_building_ids is not None:
        query = query.where(Building.id.in_(allowed_building_ids))
    if filters.room_type:
        query = query.where(Room.room_type == filters.room_type)
    if filters.gender_preference == "Male":
        query = query.where(func.lower(Room.gender_policy).in_(("male", "mixed", "unrestricted")))
    elif filters.gender_preference == "Female":
        query = query.where(func.lower(Room.gender_policy).in_(("female", "mixed", "unrestricted")))
    if filters.rent_limit is not None:
        query = query.where(rate <= filters.rent_limit)

    total = db.scalar(
        query.with_only_columns(func.count(Bed.id), maintain_column_froms=True).order_by(None)
    ) or 0
    rows = db.execute(
        query.order_by(Building.name, Floor.floor_number, Room.room_number, Bed.bed_number)
        .offset((request.page - 1) * request.page_size)
        .limit(request.page_size)
    ).all()
    results = [
        {
            "bed_id": row.bed_id,
            "bed_number": row.bed_number,
            "building_id": row.building_id,
            "building_name": row.building_name,
            "floor_name": row.floor_name,
            "room_id": row.room_id,
            "room_number": row.room_number,
            "room_type": row.room_type,
            "capacity": row.capacity,
            "occupied_beds": row.occupied_beds,
            "monthly_rent": row.monthly_rent,
            "availability": filters.bed_availability or "Available",
        }
        for row in rows
    ]
    return results, total


def _occupancy_statement(filters: SearchFilters, building_id: int | None, allowed_ids):
    total_beds = func.count(distinct(Bed.id))
    occupied_beds = func.count(distinct(Allocation.id))
    occupancy = case(
        (total_beds > 0, occupied_beds * literal(100.0) / total_beds),
        else_=literal(0.0),
    )
    if filters.occupancy_scope == "room":
        query = (
            select(
                Building.id.label("building_id"),
                Building.name.label("building_name"),
                Floor.floor_name,
                Room.id.label("room_id"),
                Room.room_number,
                Room.room_type,
                total_beds.label("total_beds"),
                occupied_beds.label("occupied_beds"),
                occupancy.label("occupancy_percentage"),
            )
            .select_from(Room)
            .join(Floor, Room.floor_id == Floor.id)
            .join(Building, Floor.building_id == Building.id)
            .outerjoin(Bed, Bed.room_id == Room.id)
            .outerjoin(
                Allocation,
                and_(Allocation.bed_id == Bed.id, Allocation.status == "Active"),
            )
            .where(Building.status == "Active", Room.status.in_(("Available", "Occupied", "Reserved")))
            .group_by(Building.id, Floor.id, Room.id)
        )
    else:
        query = (
            select(
                Building.id.label("building_id"),
                Building.name.label("building_name"),
                total_beds.label("total_beds"),
                occupied_beds.label("occupied_beds"),
                occupancy.label("occupancy_percentage"),
            )
            .select_from(Building)
            .outerjoin(Floor, Floor.building_id == Building.id)
            .outerjoin(Room, Room.floor_id == Floor.id)
            .outerjoin(Bed, Bed.room_id == Room.id)
            .outerjoin(
                Allocation,
                and_(Allocation.bed_id == Bed.id, Allocation.status == "Active"),
            )
            .where(Building.status == "Active")
            .group_by(Building.id)
        )

    if building_id is not None:
        query = query.where(Building.id == building_id)
    if allowed_ids is not None:
        query = query.where(Building.id.in_(allowed_ids))
    if filters.room_type is not None:
        query = query.where(Room.room_type == filters.room_type)
    if filters.occupancy_percentage is not None:
        comparator = {
            "gt": occupancy > filters.occupancy_percentage,
            "gte": occupancy >= filters.occupancy_percentage,
            "lt": occupancy < filters.occupancy_percentage,
            "lte": occupancy <= filters.occupancy_percentage,
        }[filters.occupancy_comparison or "gte"]
        query = query.having(comparator)
    return query, occupancy


def _search_occupancy(db: Session, request: NaturalLanguageSearchRequest, filters: SearchFilters, building_id, allowed_ids):
    query, occupancy_expr = _occupancy_statement(filters, building_id, allowed_ids)
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    order = occupancy_expr.desc() if filters.highest_occupancy else Building.name.asc()
    rows = db.execute(
        query.order_by(order)
        .offset((request.page - 1) * request.page_size)
        .limit(request.page_size)
    ).all()
    results = []
    for row in rows:
        item = {
            "building_id": row.building_id,
            "building_name": row.building_name,
            "total_beds": row.total_beds,
            "occupied_beds": row.occupied_beds,
            "occupancy_percentage": round(float(row.occupancy_percentage or 0), 2),
        }
        if filters.occupancy_scope == "room":
            item.update(
                room_id=row.room_id,
                room_number=row.room_number,
                room_type=row.room_type,
                floor_name=row.floor_name,
            )
        results.append(item)
    return results, total


def _search_residents(db: Session, request, filters, user, building_id, allowed_ids):
    query = (
        select(
            ResidentProfile.id.label("resident_id"),
            ResidentProfile.employee_id,
            ResidentProfile.status.label("resident_status"),
            User.full_name.label("resident_name"),
            Allocation.id.label("allocation_id"),
            Allocation.status.label("allocation_status"),
            Allocation.check_in_date,
            Allocation.expected_check_out_date,
            Building.id.label("building_id"),
            Building.name.label("building_name"),
            Floor.floor_name,
            Room.room_number,
            Room.room_type,
            Bed.bed_number,
        )
        .join(User, ResidentProfile.user_id == User.id)
        .join(Allocation, Allocation.resident_id == ResidentProfile.id)
        .join(Bed, Allocation.bed_id == Bed.id)
        .join(Room, Bed.room_id == Room.id)
        .join(Floor, Room.floor_id == Floor.id)
        .join(Building, Floor.building_id == Building.id)
    )
    if filters.resident_status:
        query = query.where(ResidentProfile.status == filters.resident_status)
    if filters.allocation_status:
        query = query.where(Allocation.status == filters.allocation_status)
    if filters.date_from:
        query = query.where(Allocation.check_in_date >= filters.date_from)
    if filters.date_to:
        query = query.where(Allocation.check_in_date <= filters.date_to)
    if building_id is not None:
        query = query.where(Building.id == building_id)
    if allowed_ids is not None:
        query = query.where(Building.id.in_(allowed_ids))
    if user.role == UserRole.RESIDENT:
        query = query.where(ResidentProfile.user_id == user.id)
    results, total = _database_page(db, query.order_by(Allocation.check_in_date.desc()), request.page, request.page_size)
    return [
        {
            "resident_id": row.resident_id,
            "resident_name": row.resident_name,
            "employee_id": row.employee_id,
            "resident_status": row.resident_status,
            "allocation_id": row.allocation_id,
            "allocation_status": row.allocation_status,
            "check_in_date": row.check_in_date,
            "expected_check_out_date": row.expected_check_out_date,
            "building_id": row.building_id,
            "building_name": row.building_name,
            "floor_name": row.floor_name,
            "room_number": row.room_number,
            "room_type": row.room_type,
            "bed_number": row.bed_number,
        }
        for row in results
    ], total


def _search_maintenance(db: Session, request, filters, user, building_id, allowed_ids):
    reporter_id = None
    if user.role == UserRole.RESIDENT:
        reporter_id = db.scalar(
            select(ResidentProfile.id).where(ResidentProfile.user_id == user.id)
        ) or -1
    page = maintenance.list_requests(
        db,
        page=request.page,
        page_size=request.page_size,
        status=filters.maintenance_status,
        building_id=building_id,
        reporter_id=reporter_id,
        allowed_building_ids=allowed_ids,
        assigned_to_name=filters.assigned_manager,
        date_from=filters.date_from,
        date_to=filters.date_to,
    )
    results = [
        {
            "request_id": item["id"],
            "title": item["title"],
            "category": item["category"],
            "priority": item["priority"],
            "status": item["status"],
            "reporter_name": item["reporter_name"],
            "building_name": item["building_name"],
            "floor_name": item["floor_name"],
            "room_number": item["room_number"],
            "bed_number": item["bed_number"],
            "assignee_name": item["assignee_name"],
            "reported_at": item["reported_at"],
        }
        for item in page["items"]
    ]
    return results, page["total"]


def _search_billing(db: Session, request, filters, user, building_id, allowed_ids):
    resident_id = None
    if user.role == UserRole.RESIDENT:
        resident_id = db.scalar(
            select(ResidentProfile.id).where(ResidentProfile.user_id == user.id)
        ) or -1

    if filters.billing_record_type == "payment":
        status = filters.billing_status
        page = billing.list_payments(
            db,
            page=request.page,
            page_size=request.page_size,
            resident_id=resident_id,
            status=status if status in {"Pending", "Completed", "Failed"} else None,
            building_id=building_id,
            allowed_building_ids=allowed_ids,
            payment_date_from=filters.date_from,
            payment_date_to=filters.date_to,
        )
        results = [
            {
                "payment_id": item["id"],
                "resident_name": item["resident_name"],
                "amount": item["amount"],
                "payment_date": item["payment_date"],
                "payment_method": item["payment_method"],
                "status": item["status"],
            }
            for item in page["items"]
        ]
    else:
        status = filters.billing_status
        page = billing.list_charges(
            db,
            page=request.page,
            page_size=request.page_size,
            resident_id=resident_id,
            building_id=building_id,
            charge_type=filters.charge_type,
            status=status if status in {"Pending", "Partially Paid", "Paid", "Overdue"} else None,
            allowed_building_ids=allowed_ids,
            due_date_from=filters.date_from,
            due_date_to=filters.date_to,
            outstanding_only=status == "unpaid",
        )
        results = [
            {
                "charge_id": item["id"],
                "resident_name": item["resident_name"],
                "charge_type": item["charge_type"],
                "amount": item["amount"],
                "amount_paid": item["amount_paid"],
                "outstanding_amount": item["outstanding_amount"],
                "status": item["status"],
                "due_date": item["due_date"],
                "billing_month": item["billing_month"],
                "billing_year": item["billing_year"],
            }
            for item in page["items"]
        ]
    return results, page["total"]


def _resident_profile_id(db: Session, user: User) -> int | None:
    return db.scalar(select(ResidentProfile.id).where(ResidentProfile.user_id == user.id))


def _resident_building_ids(db: Session, resident_id: int | None) -> list[int]:
    if resident_id is None:
        return []
    allocation_buildings = db.scalars(
        select(Floor.building_id)
        .join(Room, Room.floor_id == Floor.id)
        .join(Bed, Bed.room_id == Room.id)
        .join(Allocation, Allocation.bed_id == Bed.id)
        .where(Allocation.resident_id == resident_id)
    ).all()
    request_buildings = db.scalars(
        select(MaintenanceRequest.building_id)
        .where(MaintenanceRequest.reported_by == resident_id)
    ).all()
    return sorted(set(allocation_buildings).union(request_buildings))


def search_natural_language(
    db: Session,
    request: NaturalLanguageSearchRequest,
    user: User,
) -> dict:
    intent, filters, parse_message = parse_natural_language_query(request.query)
    if intent == "unsupported":
        return _paged_response(
            request, intent, filters, parse_message or "Unsupported search.", [], 0
        )

    if user.role == UserRole.RESIDENT and intent in {
        "available_beds",
        "building_occupancy",
    }:
        raise NaturalLanguageSearchError(
            "Residents may search only their own resident, maintenance, and billing records.",
            403,
        )

    if user.role == UserRole.ACCOMMODATION_MANAGER:
        allowed_ids = billing.assigned_building_ids(db, user)
    elif user.role == UserRole.RESIDENT:
        allowed_ids = _resident_building_ids(db, _resident_profile_id(db, user))
    else:
        allowed_ids = None
    building_id = _resolve_building(db, filters.building_name, allowed_ids)
    if filters.building_name and building_id is None:
        return _paged_response(
            request,
            intent,
            filters,
            "No matching building exists in your authorized search scope.",
            [],
            0,
        )

    if intent == "available_beds":
        results, total = _search_beds(
            db,
            request,
            filters,
            building_id=building_id,
            allowed_building_ids=allowed_ids,
        )
        explanation = "Showing beds that match the availability, accommodation-policy, capacity, maintenance, and requested filters."
    elif intent == "building_occupancy":
        results, total = _search_occupancy(
            db, request, filters, building_id, allowed_ids
        )
        target = "rooms" if filters.occupancy_scope == "room" else "buildings"
        explanation = f"Showing {target} with occupancy calculated from active allocations divided by registered beds."
    elif intent == "residents":
        results, total = _search_residents(
            db, request, filters, user, building_id, allowed_ids
        )
        explanation = "Showing resident allocation records within your authorized scope; only non-sensitive profile and accommodation details are included."
    elif intent == "maintenance_requests":
        results, total = _search_maintenance(
            db, request, filters, user, building_id, allowed_ids
        )
        explanation = "Showing maintenance requests within your authorized building or resident scope."
    else:
        results, total = _search_billing(
            db, request, filters, user, building_id, allowed_ids
        )
        explanation = (
            "Showing billing records within your authorized scope. Overdue and unpaid results are outstanding resident charges; pending payment records are shown separately."
        )

    return _paged_response(request, intent, filters, explanation, results, total)
