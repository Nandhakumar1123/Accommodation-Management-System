from datetime import date, datetime, time, timezone
from decimal import Decimal
from math import ceil

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.billing import BuildingBillingAssignment
from app.models.user import User, UserRole

SAFE_FIELDS = {
    "resident": {"employee_id", "department", "designation", "date_of_joining", "gender", "status"},
    "property": {"name", "building_code", "address", "total_floors", "status", "floor_number", "floor_name", "room_number", "room_type", "capacity", "amenities", "gender_policy", "bed_number"},
    "allocation": {"resident_id", "bed_id", "check_in_date", "expected_check_out_date", "actual_check_out_date", "status", "transferred_from_id"},
    "billing": {"resident_id", "allocation_id", "charge_type", "entry_type", "amount", "billing_month", "billing_year", "due_date", "status", "payment_method"},
    "maintenance": {"status", "category", "priority", "assigned_to"},
    "onboarding_assignment": {"user_id", "building_id"},
}


def record(db: Session, actor_id: int | None, action: str, entity: str, entity_id: int | None,
           description: str, *, changes: dict | None = None, building_id: int | None = None) -> AuditLog:
    safe_changes = None
    if changes:
        allowed = SAFE_FIELDS.get(entity, set())
        safe_changes = {key: value for key, value in changes.items() if key in allowed}
        safe_changes = {key: _json_safe(value) for key, value in safe_changes.items()}
        if not safe_changes:
            safe_changes = None
    item = AuditLog(actor_user_id=actor_id, action_type=action[:60], entity_type=entity[:60],
                    entity_id=entity_id, building_id=building_id,
                    description=description[:500], changes=safe_changes)
    db.add(item)
    return item


def _json_safe(value):
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (date, datetime, Decimal)):
        return str(value)
    if hasattr(value, "value"):
        return value.value
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return str(value)


def list_logs(db: Session, actor: User, *, page: int = 1, page_size: int = 25,
              date_from: date | None = None, date_to: date | None = None,
              actor_id: int | None = None, action: str | None = None,
              entity_type: str | None = None) -> dict:
    query = select(AuditLog)
    if actor.role == UserRole.ACCOMMODATION_MANAGER:
        building_ids = select(BuildingBillingAssignment.building_id).where(BuildingBillingAssignment.manager_id == actor.id)
        query = query.where(AuditLog.building_id.in_(building_ids))
    elif actor.role != UserRole.ADMIN:
        return {"items": [], "total": 0, "page": page, "page_size": page_size, "pages": 0}
    if date_from:
        query = query.where(AuditLog.created_at >= datetime.combine(date_from, time.min, timezone.utc))
    if date_to:
        query = query.where(AuditLog.created_at < datetime.combine(date_to.fromordinal(date_to.toordinal() + 1), time.min, timezone.utc))
    if actor_id is not None:
        query = query.where(AuditLog.actor_user_id == actor_id)
    if action:
        query = query.where(AuditLog.action_type.ilike(f"%{action.strip()}%"))
    if entity_type:
        query = query.where(AuditLog.entity_type == entity_type)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).offset((page-1)*page_size).limit(page_size)).all()
    actor_ids = {item.actor_user_id for item in items if item.actor_user_id is not None}
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(actor_ids))).all()) if actor_ids else {}
    return {"items": [{"id": x.id, "actor_user_id": x.actor_user_id, "actor_name": names.get(x.actor_user_id, "Deleted user"),
                       "action_type": x.action_type, "entity_type": x.entity_type, "entity_id": x.entity_id,
                       "description": x.description, "changes": x.changes, "created_at": x.created_at} for x in items],
            "total": total, "page": page, "page_size": page_size, "pages": ceil(total/page_size) if total else 0}
