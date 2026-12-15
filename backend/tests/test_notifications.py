from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.models import Notification, User, UserRole
from app.services.notifications import add_notification


def make_user(db: Session, role: UserRole, label: str) -> User:
    user = User(
        full_name=label,
        email=f"{label.lower().replace(' ', '.')}@notifications.test",
        hashed_password="not-a-real-password",
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def test_notification_apis_are_authenticated_and_scoped_to_recipient(
    client: TestClient, database_session: Session
):
    owner = make_user(database_session, UserRole.RESIDENT, "Notification Owner")
    other = make_user(database_session, UserRole.RESIDENT, "Other Resident")
    owner_item = Notification(
        user_id=owner.id,
        notification_type="allocation",
        title="Allocation updated",
        message="Your expected check-out date changed.",
        related_entity_type="allocation",
        related_entity_id=12,
    )
    other_item = Notification(
        user_id=other.id,
        notification_type="billing",
        title="Rent due",
        message="Your rent is due.",
    )
    database_session.add_all([owner_item, other_item])
    database_session.commit()

    assert client.get("/api/notifications").status_code == 401
    response = client.get("/api/notifications?page=1&page_size=1", headers=auth(owner))
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert [item["title"] for item in response.json()["items"]] == ["Allocation updated"]
    assert client.get("/api/notifications/unread-count", headers=auth(owner)).json() == {
        "unread_count": 1
    }

    assert client.patch(
        f"/api/notifications/{other_item.id}/read", headers=auth(owner)
    ).status_code == 404
    marked = client.patch(
        f"/api/notifications/{owner_item.id}/read", headers=auth(owner)
    )
    assert marked.status_code == 200
    assert marked.json()["is_read"] is True
    assert marked.json()["read_at"] is not None
    assert client.get("/api/notifications/unread-count", headers=auth(owner)).json() == {
        "unread_count": 0
    }

    database_session.refresh(other_item)
    assert other_item.is_read is False


def test_mark_all_read_only_updates_current_users_notifications(
    client: TestClient, database_session: Session
):
    owner = make_user(database_session, UserRole.RESIDENT, "Notification Owner")
    other = make_user(database_session, UserRole.ADMIN, "Other Admin")
    own_items = [
        Notification(
            user_id=owner.id,
            notification_type="maintenance",
            title=f"Request {index}",
            message="Status changed.",
        )
        for index in range(2)
    ]
    other_item = Notification(
        user_id=other.id,
        notification_type="billing",
        title="Other account",
        message="Private",
    )
    database_session.add_all([*own_items, other_item])
    database_session.commit()

    response = client.patch("/api/notifications/read-all", headers=auth(owner))
    assert response.status_code == 200
    assert response.json() == {"updated_count": 2}
    assert client.patch("/api/notifications/read-all", headers=auth(owner)).json() == {
        "updated_count": 0
    }
    database_session.refresh(other_item)
    assert other_item.is_read is False


def test_deduplicated_notifications_are_idempotent(database_session: Session):
    user = make_user(database_session, UserRole.RESIDENT, "Notification Owner")
    values = {
        "user_id": user.id,
        "notification_type": "billing",
        "title": "Rent due",
        "message": "A real rent charge is due.",
        "related_entity_type": "resident_charge",
        "related_entity_id": 25,
        "dedupe_key": f"rent-due:25:user:{user.id}",
    }

    assert add_notification(database_session, **values) is True
    assert add_notification(database_session, **values) is False
    database_session.commit()
    assert database_session.query(Notification).filter_by(user_id=user.id).count() == 1
