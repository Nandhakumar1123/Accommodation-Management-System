from app.core.security import create_access_token
from app.models import User, UserRole


def auth(user):
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def make_user(db, role, email):
    user = User(full_name=email.split("@")[0], email=email, hashed_password="test-hash", role=role)
    db.add(user); db.commit(); db.refresh(user)
    return user


def payload(role="Accommodation Manager"):
    return {"full_name": "New Staff", "email": "new-staff@example.com", "mobile_number": "+1 202-555-0142",
            "password": "Secure-Temporary-Password-42", "role": role}


def test_admin_can_create_and_search_users_without_hash(client, database_session):
    admin = make_user(database_session, UserRole.ADMIN, "admin@example.com")
    created = client.post("/api/users", headers=auth(admin), json=payload())
    assert created.status_code == 201
    assert created.json()["role"] == UserRole.ACCOMMODATION_MANAGER.value
    assert "hashed_password" not in created.json()
    listed = client.get("/api/users?q=New%20Staff&role=Accommodation%20Manager", headers=auth(admin))
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert "hashed_password" not in str(listed.json())


def test_non_admin_cannot_use_user_management(client, database_session):
    manager = make_user(database_session, UserRole.ACCOMMODATION_MANAGER, "manager@example.com")
    assert client.get("/api/users", headers=auth(manager)).status_code == 403
    assert client.post("/api/users", headers=auth(manager), json=payload()).status_code == 403


def test_admin_cannot_create_another_admin_or_deactivate_self(client, database_session):
    admin = make_user(database_session, UserRole.ADMIN, "admin@example.com")
    assert client.post("/api/users", headers=auth(admin), json=payload("Admin")).status_code == 422
    response = client.patch(f"/api/users/{admin.id}/active", headers=auth(admin), json={"is_active": False})
    assert response.status_code == 409
    assert database_session.get(User, admin.id).is_active
