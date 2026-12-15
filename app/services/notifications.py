from datetime import date, datetime, timedelta, timezone
from math import ceil

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.notification import Notification
from app.models.resident import ResidentProfile
from app.models.user import User


def _out(item: Notification) -> dict:
    return {
        "id": item.id,
        "notification_type": item.notification_type,
        "title": item.title,
        "message": item.message,
        "related_entity_type": item.related_entity_type,
        "related_entity_id": item.related_entity_id,
        "created_at": item.created_at,
        "is_read": item.is_read,
        "read_at": item.read_at,
    }


def add_notification(
    db: Session,
    *,
    user_id: int,
    notification_type: str,
    title: str,
    message: str,
    related_entity_type: str | None = None,
    related_entity_id: int | None = None,
    dedupe_key: str | None = None,
) -> bool:
    active_user_id = db.scalar(
        select(User.id).where(User.id == user_id, User.is_active.is_(True))
    )
    if active_user_id is None:
        return False

    values = {
        "user_id": user_id,
        "notification_type": notification_type,
        "title": title,
        "message": message,
        "related_entity_type": related_entity_type,
        "related_entity_id": related_entity_id,
        "dedupe_key": dedupe_key,
    }
    if dedupe_key is None:
        db.add(Notification(**values))
        return True

    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        existing = db.scalar(
            select(Notification.id).where(Notification.dedupe_key == dedupe_key)
        )
        if existing is not None:
            return False
        db.add(Notification(**values))
        return True

    result = db.execute(
        insert(Notification)
        .values(**values)
        .on_conflict_do_nothing(index_elements=[Notification.dedupe_key])
    )
    return result.rowcount == 1


def maintenance_recipients(
    db: Session,
    *,
    reporter_user_id: int,
    building_id: int,
    actor_id: int,
) -> tuple[set[int], set[int]]:
    from app.models.billing import BuildingBillingAssignment
    from app.models.property import Building
    from app.models.user import UserRole

    staff_ids = set(
        db.scalars(
            select(User.id).where(
                User.is_active.is_(True),
                User.role == UserRole.ADMIN,
            )
        ).all()
    )
    manager_ids = set(
        db.scalars(
            select(BuildingBillingAssignment.manager_id)
            .join(User, User.id == BuildingBillingAssignment.manager_id)
            .join(Building, Building.id == BuildingBillingAssignment.building_id)
            .where(
                BuildingBillingAssignment.building_id == building_id,
                User.is_active.is_(True),
                User.role == UserRole.ACCOMMODATION_MANAGER,
            )
        ).all()
    )
    staff_ids.update(manager_ids)
    staff_ids.discard(actor_id)
    return {reporter_user_id}, staff_ids


def list_notifications(
    db: Session,
    *,
    user_id: int,
    page: int = 1,
    page_size: int = 20,
    unread_only: bool = False,
) -> dict:
    query = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        query = query.where(Notification.is_read.is_(False))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query.order_by(Notification.created_at.desc(), Notification.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [_out(item) for item in items],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": ceil(total / page_size) if total else 0,
    }


def unread_count(db: Session, user_id: int) -> int:
    return db.scalar(
        select(func.count()).select_from(Notification).where(
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
    ) or 0


def mark_notification_read(
    db: Session,
    *,
    user_id: int,
    notification_id: int,
) -> dict | None:
    item = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user_id,
        )
    )
    if item is None:
        return None
    if not item.is_read:
        item.is_read = True
        item.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(item)
    return _out(item)


def mark_all_read(db: Session, user_id: int) -> int:
    result = db.execute(
        update(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True, read_at=datetime.now(timezone.utc))
    )
    db.commit()
    return result.rowcount or 0


def process_rent_reminders(
    db: Session,
    *,
    as_of: date | None = None,
    due_soon_days: int = 3,
) -> dict[str, int]:
    from app.services import billing

    today = as_of or date.today()
    try:
        due_soon = billing.list_charges(
            db,
            page=1,
            page_size=100000,
            charge_type="Rent",
            due_date_from=today,
            due_date_to=today + timedelta(days=due_soon_days),
        )["items"]
        overdue = billing.list_charges(
            db,
            page=1,
            page_size=100000,
            charge_type="Rent",
            due_date_to=today - timedelta(days=1),
            status="Overdue",
        )["items"]
        profile_user_ids = dict(
            db.execute(
                select(ResidentProfile.id, ResidentProfile.user_id).where(
                    ResidentProfile.id.in_(
                        {item["resident_id"] for item in due_soon + overdue}
                    )
                )
            ).all()
        ) if due_soon or overdue else {}

        due_notifications = 0
        overdue_notifications = 0
        for item in due_soon:
            if item["entry_type"] != "Charge" or item["status"] == "Paid":
                continue
            user_id = profile_user_ids.get(item["resident_id"])
            if user_id is not None and add_notification(
                db,
                user_id=user_id,
                notification_type="billing",
                title="Rent payment due soon",
                message=(
                    f"Your rent charge of INR {item['outstanding_amount']} is due on "
                    f"{item['due_date']}."
                ),
                related_entity_type="resident_charge",
                related_entity_id=item["id"],
                dedupe_key=f"rent-due:{item['id']}:user:{user_id}",
            ):
                due_notifications += 1
        for item in overdue:
            if item["entry_type"] != "Charge" or item["status"] != "Overdue":
                continue
            user_id = profile_user_ids.get(item["resident_id"])
            if user_id is not None and add_notification(
                db,
                user_id=user_id,
                notification_type="billing",
                title="Rent payment overdue",
                message=(
                    f"Your rent charge of INR {item['outstanding_amount']} was due on "
                    f"{item['due_date']} and remains unpaid."
                ),
                related_entity_type="resident_charge",
                related_entity_id=item["id"],
                dedupe_key=f"rent-overdue:{item['id']}:user:{user_id}",
            ):
                overdue_notifications += 1
        db.commit()
        return {
            "due_notifications_created": due_notifications,
            "overdue_notifications_created": overdue_notifications,
        }
    except Exception:
        db.rollback()
        raise
