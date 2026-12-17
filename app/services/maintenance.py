from datetime import date, datetime, timezone
from math import ceil

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.maintenance import MaintenanceEvent, MaintenanceRequest
from app.models.allocation import Allocation
from app.models.property import Bed, Building, Floor, Room
from app.models.resident import ResidentProfile
from app.models.user import User, UserRole
from app.services.notifications import add_notification, maintenance_recipients


class MaintenanceError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code


def _now():
    return datetime.now(timezone.utc)


def _validate_location(db: Session, building_id: int, room_id: int | None, bed_id: int | None):
    building = db.get(Building, building_id)
    if building is None:
        raise MaintenanceError("Building not found", 404)
    room = None
    if room_id is not None:
        room = db.get(Room, room_id)
        if room is None:
            raise MaintenanceError("Room not found", 404)
        floor = db.get(Floor, room.floor_id)
        if floor is None or floor.building_id != building.id:
            raise MaintenanceError("Room does not belong to the selected building", 422)
    if bed_id is not None:
        if room_id is None:
            raise MaintenanceError("A room must be selected when a bed is specified", 422)
        bed = db.get(Bed, bed_id)
        if bed is None:
            raise MaintenanceError("Bed not found", 404)
        bed_room = db.get(Room, bed.room_id)
        floor = db.get(Floor, bed_room.floor_id) if bed_room else None
        if bed_room is None or floor is None or floor.building_id != building.id:
            raise MaintenanceError("Bed does not belong to the selected building", 422)
        if room_id is not None and bed.room_id != room_id:
            raise MaintenanceError("Bed does not belong to the selected room", 422)


def _event(db, request_id, actor_id, event_type, old_status=None, new_status=None, notes=None):
    db.add(MaintenanceEvent(
        request_id=request_id,
        changed_by=actor_id,
        event_type=event_type,
        old_status=old_status,
        new_status=new_status,
        notes=notes,
    ))


def _commit(db: Session):
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise MaintenanceError("Maintenance request conflicts with existing records", 409) from error


def create_request(db: Session, values: dict, actor: User) -> MaintenanceRequest:
    try:
        if actor.role == UserRole.RESIDENT:
            reporter = db.scalar(select(ResidentProfile).where(ResidentProfile.user_id == actor.id))
            if reporter is None or reporter.status != "Active":
                raise MaintenanceError("An active resident profile is required to report maintenance", 403)
            if values.get("reported_by") not in (None, reporter.id):
                raise MaintenanceError("Residents can only report maintenance for themselves", 403)
            allocation = db.scalar(
                select(Allocation).where(Allocation.resident_id == reporter.id, Allocation.status == "Active")
                .order_by(Allocation.id.desc()).limit(1)
            )
            if allocation is None:
                raise MaintenanceError("An active accommodation allocation is required to report maintenance", 403)
            assigned_bed = db.get(Bed, allocation.bed_id)
            assigned_room = db.get(Room, assigned_bed.room_id) if assigned_bed else None
            assigned_floor = db.get(Floor, assigned_room.floor_id) if assigned_room else None
            if assigned_bed is None or assigned_room is None or assigned_floor is None:
                raise MaintenanceError("Your accommodation assignment is incomplete; contact accommodation staff", 409)
            if values["building_id"] != assigned_floor.building_id:
                raise MaintenanceError("Residents can only report issues in their assigned building", 403)
            if values.get("room_id") not in (None, assigned_room.id):
                raise MaintenanceError("Residents can only report issues in their assigned room", 403)
            if values.get("bed_id") not in (None, assigned_bed.id):
                raise MaintenanceError("Residents can only report issues for their assigned bed", 403)
            reported_by = reporter.id
        else:
            reported_by = values.get("reported_by")
            if reported_by is None:
                raise MaintenanceError("reported_by is required for staff-created requests", 422)
            reporter = db.get(ResidentProfile, reported_by)
            if reporter is None:
                raise MaintenanceError("Resident profile not found", 404)

        _validate_location(db, values["building_id"], values.get("room_id"), values.get("bed_id"))
        request = MaintenanceRequest(
            title=values["title"],
            description=values["description"],
            category=values["category"],
            priority=values["priority"],
            status="Open",
            reported_by=reported_by,
            building_id=values["building_id"],
            room_id=values.get("room_id"),
            bed_id=values.get("bed_id"),
        )
        db.add(request)
        db.flush()
        _event(db, request.id, actor.id, "Created", new_status="Open")
        reporter_recipients, staff_recipients = maintenance_recipients(
            db,
            reporter_user_id=reporter.user_id,
            building_id=request.building_id,
            actor_id=actor.id,
        )
        for user_id in reporter_recipients:
            add_notification(
                db,
                user_id=user_id,
                notification_type="maintenance",
                title="Maintenance request submitted",
                message=f"Your maintenance request '{request.title}' was submitted.",
                related_entity_type="maintenance_request",
                related_entity_id=request.id,
            )
        for user_id in staff_recipients:
            add_notification(
                db,
                user_id=user_id,
                notification_type="maintenance",
                title="New maintenance request",
                message=(
                    f"{reporter.user.full_name} reported '{request.title}' "
                    f"at {request.building.name}."
                ),
                related_entity_type="maintenance_request",
                related_entity_id=request.id,
            )
        _commit(db)
        return get_request(db, request.id)
    except Exception:
        db.rollback()
        raise


def _request_query(include_history=False):
    query = select(MaintenanceRequest).options(
        joinedload(MaintenanceRequest.reporter).joinedload(ResidentProfile.user),
        joinedload(MaintenanceRequest.building),
        joinedload(MaintenanceRequest.room).joinedload(Room.floor),
        joinedload(MaintenanceRequest.bed),
        joinedload(MaintenanceRequest.assignee),
    )
    if include_history:
        query = query.options(selectinload(MaintenanceRequest.history).joinedload(MaintenanceEvent.actor))
    return query


def _format(request: MaintenanceRequest, include_history=False):
    value = {
        "id": request.id,
        "title": request.title,
        "description": request.description,
        "category": request.category,
        "priority": request.priority,
        "status": request.status,
        "reported_by": request.reported_by,
        "reporter_name": request.reporter.user.full_name,
        "building_id": request.building_id,
        "building_name": request.building.name,
        "floor_name": request.room.floor.floor_name if request.room and request.room.floor else None,
        "room_id": request.room_id,
        "room_number": request.room.room_number if request.room else None,
        "bed_id": request.bed_id,
        "bed_number": request.bed.bed_number if request.bed else None,
        "assigned_to": request.assigned_to,
        "assignee_name": request.assignee.full_name if request.assignee else None,
        "resolution_notes": request.resolution_notes,
        "reported_at": request.reported_at,
        "assigned_at": request.assigned_at,
        "resolved_at": request.resolved_at,
        "created_at": request.created_at,
        "updated_at": request.updated_at,
    }
    if include_history:
        value["history"] = [
            {
                "id": event.id,
                "changed_by": event.changed_by,
                "actor_name": event.actor.full_name,
                "event_type": event.event_type,
                "old_status": event.old_status,
                "new_status": event.new_status,
                "notes": event.notes,
                "created_at": event.created_at,
            }
            for event in request.history
        ]
    return value


def get_request(db: Session, request_id: int) -> dict:
    request = db.scalar(_request_query(include_history=True).where(MaintenanceRequest.id == request_id))
    if request is None:
        raise MaintenanceError("Maintenance request not found", 404)
    return _format(request, include_history=True)


def _get_locked(db: Session, request_id: int) -> MaintenanceRequest:
    request = db.scalar(
        select(MaintenanceRequest).where(MaintenanceRequest.id == request_id).with_for_update()
    )
    if request is None:
        raise MaintenanceError("Maintenance request not found", 404)
    return request


def update_request(db: Session, request_id: int, values: dict, actor: User) -> dict:
    try:
        request = _get_locked(db, request_id)
        if actor.role == UserRole.RESIDENT:
            reporter = db.scalar(select(ResidentProfile.id).where(ResidentProfile.user_id == actor.id))
            if reporter != request.reported_by:
                raise MaintenanceError("Maintenance request not found", 404)
            if request.status != "Open":
                raise MaintenanceError("Residents can only edit open requests", 409)
            if {"building_id", "room_id", "bed_id"}.intersection(values):
                raise MaintenanceError("Residents cannot change the location of a maintenance request", 403)
        elif actor.role not in (UserRole.ADMIN, UserRole.ACCOMMODATION_MANAGER):
            raise MaintenanceError("Insufficient permissions", 403)

        if request.status == "Closed":
            raise MaintenanceError("Closed requests cannot be edited", 409)
        changes = {key: value for key, value in values.items() if key in {"title", "description", "category", "priority"} and value is not None}
        location_fields = {"building_id", "room_id", "bed_id"}
        if location_fields.intersection(values):
            building_id = values.get("building_id", request.building_id)
            room_id = values.get("room_id", request.room_id)
            bed_id = values.get("bed_id", request.bed_id)
            _validate_location(db, building_id, room_id, bed_id)
            changes.update(building_id=building_id, room_id=room_id, bed_id=bed_id)
        for key, value in changes.items():
            setattr(request, key, value)
        _event(db, request.id, actor.id, "Details Updated", old_status=request.status, new_status=request.status)
        _commit(db)
        return get_request(db, request.id)
    except Exception:
        db.rollback()
        raise


def assign_request(db: Session, request_id: int, assigned_to: int, actor: User, notes: str | None) -> dict:
    try:
        request = _get_locked(db, request_id)
        assignee = db.get(User, assigned_to)
        if assignee is None or not assignee.is_active or assignee.role not in (UserRole.ADMIN, UserRole.ACCOMMODATION_MANAGER):
            raise MaintenanceError("Assignee must be an active Admin or Accommodation Manager", 422)
        if request.status in ("Resolved", "Closed"):
            raise MaintenanceError("Resolved or closed requests cannot be assigned", 409)
        old_status = request.status
        request.assigned_to = assignee.id
        request.assigned_at = _now()
        if request.status == "Open":
            request.status = "Assigned"
        _event(db, request.id, actor.id, "Assigned", old_status, request.status, notes)
        if old_status != request.status:
            _notify_status_change(db, request, old_status, request.status, actor.id)
        _commit(db)
        return get_request(db, request.id)
    except Exception:
        db.rollback()
        raise


STATUS_TRANSITIONS = {
    "Open": {"Assigned", "Closed"},
    "Assigned": {"In Progress", "Closed"},
    "In Progress": {"Resolved", "Closed"},
    "Resolved": {"In Progress", "Closed"},
    "Closed": set(),
}


def update_status(db: Session, request_id: int, next_status: str, resolution_notes: str | None, actor: User) -> dict:
    try:
        request = _get_locked(db, request_id)
        if next_status not in STATUS_TRANSITIONS[request.status]:
            raise MaintenanceError(f"Cannot change status from {request.status} to {next_status}", 409)
        if next_status in ("Assigned", "In Progress", "Resolved") and request.assigned_to is None:
            raise MaintenanceError("Assign the request before changing it to this status", 409)
        if next_status == "Resolved" and not resolution_notes:
            raise MaintenanceError("Resolution notes are required to resolve a request", 422)

        old_status = request.status
        request.status = next_status
        if next_status == "Resolved":
            request.resolution_notes = resolution_notes
            request.resolved_at = _now()
        elif old_status == "Resolved" and next_status == "In Progress":
            request.resolved_at = None
            request.resolution_notes = None
        _event(db, request.id, actor.id, "Status Changed", old_status, next_status, resolution_notes)
        _notify_status_change(db, request, old_status, next_status, actor.id)
        _commit(db)
        return get_request(db, request.id)
    except Exception:
        db.rollback()
        raise


def _notify_status_change(
    db: Session,
    request: MaintenanceRequest,
    old_status: str,
    next_status: str,
    actor_id: int,
) -> None:
    reporter_user_id = db.scalar(
        select(ResidentProfile.user_id).where(ResidentProfile.id == request.reported_by)
    )
    recipient_ids = {reporter_user_id} if reporter_user_id is not None else set()
    if request.assigned_to is not None and request.assigned_to != actor_id:
        recipient_ids.add(request.assigned_to)
    for user_id in recipient_ids:
        add_notification(
            db,
            user_id=user_id,
            notification_type="maintenance",
            title="Maintenance request status changed",
            message=(
                f"'{request.title}' changed from {old_status} to {next_status}."
            ),
            related_entity_type="maintenance_request",
            related_entity_id=request.id,
        )


def list_requests(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    category: str | None = None,
    priority: str | None = None,
    status: str | None = None,
    building_id: int | None = None,
    reporter_id: int | None = None,
    allowed_building_ids: list[int] | None = None,
    assigned_to_name: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
):
    query = select(MaintenanceRequest)
    if category:
        query = query.where(MaintenanceRequest.category == category)
    if priority:
        query = query.where(MaintenanceRequest.priority == priority)
    if status:
        query = query.where(MaintenanceRequest.status == status)
    if building_id is not None:
        query = query.where(MaintenanceRequest.building_id == building_id)
    if allowed_building_ids is not None:
        query = query.where(MaintenanceRequest.building_id.in_(allowed_building_ids))
    if reporter_id is not None:
        query = query.where(MaintenanceRequest.reported_by == reporter_id)
    if assigned_to_name:
        query = query.join(User, MaintenanceRequest.assigned_to == User.id).where(
            User.full_name.ilike(f"%{assigned_to_name.strip()}%")
        )
    if date_from is not None:
        query = query.where(func.date(MaintenanceRequest.reported_at) >= date_from)
    if date_to is not None:
        query = query.where(func.date(MaintenanceRequest.reported_at) <= date_to)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.options(
            joinedload(MaintenanceRequest.reporter).joinedload(ResidentProfile.user),
            joinedload(MaintenanceRequest.building),
            joinedload(MaintenanceRequest.room).joinedload(Room.floor),
            joinedload(MaintenanceRequest.bed),
            joinedload(MaintenanceRequest.assignee),
        ).order_by(MaintenanceRequest.reported_at.desc(), MaintenanceRequest.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).unique().all()
    return {
        "items": [_format(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": ceil(total / page_size) if total else 0,
    }


def room_maintenance_overview(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 12,
    building_id: int | None = None,
    maintenance_status: str | None = None,
    priority: str | None = None,
    search: str | None = None,
    allowed_building_ids: list[int] | None = None,
):
    request_conditions = [MaintenanceRequest.status.in_(("Open", "Assigned", "In Progress"))]
    if maintenance_status:
        request_conditions.append(MaintenanceRequest.status == maintenance_status)
    if priority:
        request_conditions.append(MaintenanceRequest.priority == priority)

    room_ids = (
        select(Room.id)
        .join(Floor, Room.floor_id == Floor.id)
        .join(Building, Floor.building_id == Building.id)
        .join(MaintenanceRequest, MaintenanceRequest.room_id == Room.id)
        .where(*request_conditions)
    )
    if building_id is not None:
        room_ids = room_ids.where(Building.id == building_id)
    if allowed_building_ids is not None:
        room_ids = room_ids.where(Building.id.in_(allowed_building_ids))
    if search and search.strip():
        room_ids = room_ids.where(Room.room_number.ilike(f"%{search.strip()}%"))
    room_ids = room_ids.distinct()

    total = db.scalar(select(func.count()).select_from(room_ids.subquery())) or 0
    room_rows = db.execute(
        select(Room, Floor.floor_number, Building.id, Building.name)
        .join(Floor, Room.floor_id == Floor.id)
        .join(Building, Floor.building_id == Building.id)
        .where(Room.id.in_(room_ids))
        .order_by(Building.name, Floor.floor_number, Room.room_number)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    page_room_ids = [row[0].id for row in room_rows]
    requests_by_room: dict[int, list[MaintenanceRequest]] = {}
    if page_room_ids:
        requests = db.scalars(
            select(MaintenanceRequest)
            .options(joinedload(MaintenanceRequest.assignee))
            .where(
                MaintenanceRequest.room_id.in_(page_room_ids),
                *request_conditions,
            )
            .order_by(MaintenanceRequest.created_at.desc(), MaintenanceRequest.id.desc())
        ).unique().all()
        for request in requests:
            requests_by_room.setdefault(request.room_id, []).append(request)

    priority_rank = {"Low": 1, "Medium": 2, "High": 3, "Urgent": 4}
    items = []
    for room, floor_number, room_building_id, building_name in room_rows:
        room_requests = requests_by_room[room.id]
        items.append({
            "room_id": room.id,
            "building_id": room_building_id,
            "building_name": building_name,
            "floor_number": floor_number,
            "room_number": room.room_number,
            "room_status": room.status,
            "unresolved_request_count": len(room_requests),
            "highest_unresolved_priority": max(
                room_requests,
                key=lambda request: priority_rank[request.priority],
            ).priority,
            "maintenance_status": room_requests[0].status,
            "requests": [
                {
                    "id": request.id,
                    "title": request.title,
                    "description": request.description,
                    "priority": request.priority,
                    "status": request.status,
                    "created_at": request.created_at,
                    "assigned_to": request.assigned_to,
                    "assigned_staff_name": request.assignee.full_name if request.assignee else None,
                }
                for request in room_requests
            ],
        })

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": ceil(total / page_size) if total else 0,
    }
