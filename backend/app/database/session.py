from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text, event, inspect, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_database_url
from app.database.base import Base


def _audit_flush(session: Session, flush_context, instances) -> None:
    from app.models.audit_log import AuditLog
    from app.services.audit import SAFE_FIELDS

    actor_id = session.info.get("audit_actor_id")
    if actor_id is None:
        return
    tracked = {
        "ResidentProfile": ("resident", {"employee_id", "department", "designation", "date_of_joining", "gender", "status"}),
        "Building": ("property", SAFE_FIELDS["property"]), "Floor": ("property", SAFE_FIELDS["property"]),
        "Room": ("property", SAFE_FIELDS["property"]), "Bed": ("property", SAFE_FIELDS["property"]),
        "Allocation": ("allocation", SAFE_FIELDS["allocation"]), "ResidentCharge": ("billing", SAFE_FIELDS["billing"]),
        "Payment": ("billing", SAFE_FIELDS["billing"]), "MaintenanceRequest": ("maintenance", SAFE_FIELDS["maintenance"]),
        "User": ("user", {"role", "is_active"}), "BuildingBillingAssignment": ("permission", {"manager_id", "building_id"}),
        "ResidentOnboardingAssignment": ("onboarding_assignment", {"user_id", "building_id"}),
    }
    pending = session.info.setdefault("audit_pending_models", {})
    for obj in list(session.new) + list(session.dirty) + list(session.deleted):
        kind = type(obj).__name__
        if kind not in tracked or isinstance(obj, AuditLog) or id(obj) in pending:
            continue
        entity, fields = tracked[kind]
        state = inspect(obj)
        changes = {}
        for field in fields:
            if not hasattr(obj, field):
                continue
            attr = state.attrs[field]
            if obj in session.new or obj in session.deleted or attr.history.has_changes():
                old = attr.history.deleted[0] if attr.history.deleted else None
                new = getattr(obj, field)
                if hasattr(old, "value"): old = old.value
                if hasattr(new, "value"): new = new.value
                changes[field] = {"before": str(old) if old is not None else None, "after": str(new) if new is not None else None}
        if changes:
            action = "created" if obj in session.new else "deleted" if obj in session.deleted else "updated"
            entity_id = getattr(obj, "id", None)
            building_id = getattr(obj, "building_id", None)
            if kind == "Floor" and building_id is None: building_id = obj.building_id
            if kind in {"Room", "Bed"}:
                room = getattr(obj, "room", None) if kind == "Bed" else obj
                floor = getattr(room, "floor", None) if room else None
                building_id = getattr(floor, "building_id", None)
            if kind == "Allocation":
                bed = getattr(obj, "bed", None)
                room = getattr(bed, "room", None) if bed else None
                floor = getattr(room, "floor", None) if room else None
                building_id = getattr(floor, "building_id", None)
            if kind in {"ResidentCharge", "Payment"}:
                resident = getattr(obj, "resident", None)
                allocation = getattr(obj, "allocation", None)
                bed = getattr(allocation, "bed", None) if allocation else None
                room = getattr(bed, "room", None) if bed else None
                floor = getattr(room, "floor", None) if room else None
                building_id = getattr(floor, "building_id", None)
            if kind in {"ResidentProfile", "Payment"} and building_id is None:
                from app.models.allocation import Allocation
                from app.models.property import Bed, Room, Floor
                resident_id = getattr(obj, "id", None) if kind == "ResidentProfile" else getattr(obj, "resident_id", None)
                if resident_id is not None:
                    building_id = session.scalar(
                        select(Floor.building_id)
                        .join(Room, Room.floor_id == Floor.id)
                        .join(Bed, Bed.room_id == Room.id)
                        .join(Allocation, Allocation.bed_id == Bed.id)
                        .where(Allocation.resident_id == resident_id, Allocation.status == "Active")
                        .limit(1)
                    )
            from app.services.audit import record
            audit_item = record(session, actor_id, action, entity, entity_id, f"{entity.title()} {action}", changes=changes, building_id=building_id)
            pending[id(obj)] = (audit_item, obj)


def _finish_audit_flush(session: Session, flush_context) -> None:
    pending = session.info.get("audit_pending_models", {})
    for key, (audit_item, obj) in list(pending.items()):
        audit_item.entity_id = getattr(obj, "id", None)
        if audit_item.building_id is None:
            kind = type(obj).__name__
            audit_item.building_id = getattr(obj, "building_id", None)
            if kind == "Building":
                audit_item.building_id = getattr(obj, "id", None)
            if kind in {"Floor", "Room", "Bed", "Allocation", "ResidentCharge", "Payment"}:
                if kind == "Floor":
                    audit_item.building_id = obj.building_id
                elif kind == "Room":
                    audit_item.building_id = getattr(getattr(obj, "floor", None), "building_id", None)
                elif kind == "Bed":
                    audit_item.building_id = getattr(getattr(getattr(obj, "room", None), "floor", None), "building_id", None)
                elif kind == "Allocation":
                    audit_item.building_id = getattr(getattr(getattr(getattr(obj, "bed", None), "room", None), "floor", None), "building_id", None)
            if audit_item.building_id is None and kind in {"ResidentProfile", "Payment"}:
                from app.models.allocation import Allocation
                from app.models.property import Bed, Room, Floor
                resident_id = getattr(obj, "id", None) if kind == "ResidentProfile" else getattr(obj, "resident_id", None)
                if resident_id is not None:
                    audit_item.building_id = session.scalar(
                        select(Floor.building_id).join(Room, Room.floor_id == Floor.id)
                        .join(Bed, Bed.room_id == Room.id).join(Allocation, Allocation.bed_id == Bed.id)
                        .where(Allocation.resident_id == resident_id, Allocation.status == "Active").limit(1)
                    )
        pending.pop(key, None)


event.listen(Session, "before_flush", _audit_flush)
event.listen(Session, "after_flush_postexec", _finish_audit_flush)


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return create_engine(get_database_url(), pool_pre_ping=True)


SessionLocal = sessionmaker(autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    database = SessionLocal(bind=get_engine())
    try:
        yield database
    finally:
        database.close()


def check_database_connection() -> None:
    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1")).scalar_one()
