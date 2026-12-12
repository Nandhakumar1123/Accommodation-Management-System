from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.models import User, UserRole


def account(db: Session, role: UserRole, name: str = "Test Resident") -> User:
    user = User(full_name=name, email=f"{name.lower().replace(' ','.')}@example.com", hashed_password="never-return-this", role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def headers(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def payload(user_id: int, **updates) -> dict:
    values = {
        "user_id": user_id,
        "employee_id": "EMP-100",
        "phone_number": "+919876543210",
        "department": "Engineering",
        "designation": "Engineer",
        "date_of_joining": "2022-01-10",
        "gender": "Female",
        "emergency_contact_name": "Ravi Resident",
        "emergency_contact_number": "9876543210",
        "address": "Campus Road",
    }
    values.update(updates)
    return values


def create(client: TestClient, actor: User, resident_user: User, **updates):
    return client.post("/api/residents", headers=headers(actor), json=payload(resident_user.id, **updates))


def test_create_resident_profile_without_auth_fields(client, database_session):
    manager = account(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager")
    resident_user = account(database_session, UserRole.RESIDENT)

    response = create(client, manager, resident_user)

    assert response.status_code == 201
    body = response.json()
    assert body["employee_id"] == "EMP-100"
    assert body["user"]["full_name"] == resident_user.full_name
    assert "hashed_password" not in str(body)
    assert "email" not in body["user"]
    assert "access_token" not in str(body)


def test_duplicate_employee_id_and_duplicate_user_profile_are_conflicts(client, database_session):
    admin = account(database_session, UserRole.ADMIN, "Admin")
    first = account(database_session, UserRole.RESIDENT, "First Resident")
    second = account(database_session, UserRole.RESIDENT, "Second Resident")
    assert create(client, admin, first).status_code == 201

    duplicate_employee = create(client, admin, second)
    duplicate_employee_payload = payload(second.id, employee_id="EMP-200")
    duplicate_user = client.post("/api/residents", headers=headers(admin), json=duplicate_employee_payload)
    assert duplicate_employee.status_code == 409
    assert duplicate_user.status_code == 201
    duplicate_user = client.post("/api/residents", headers=headers(admin), json=payload(first.id, employee_id="EMP-300"))
    assert duplicate_user.status_code == 409


def test_invalid_user_reference_and_invalid_phone_are_rejected(client, database_session):
    admin = account(database_session, UserRole.ADMIN, "Admin")
    invalid_reference = client.post("/api/residents", headers=headers(admin), json=payload(9000))
    assert invalid_reference.status_code == 404
    resident_user = account(database_session, UserRole.RESIDENT)
    invalid_phone = create(client, admin, resident_user, phone_number="not-a-number")
    assert invalid_phone.status_code == 422


def test_search_filter_and_pagination(client, database_session):
    manager = account(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager")
    for index, (name, dept) in enumerate((("Asha One", "Engineering"), ("Bela Two", "Finance"), ("Chandra Three", "Engineering")), start=1):
        resident_user = account(database_session, UserRole.RESIDENT, name)
        response = create(client, manager, resident_user, employee_id=f"EMP-{index}", department=dept)
        assert response.status_code == 201

    filtered = client.get("/api/residents/search?q=EMP-3&department=Engineering", headers=headers(manager))
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["user"]["full_name"] == "Chandra Three"
    page = client.get("/api/residents?page=2&page_size=2&sort_by=name", headers=headers(manager))
    assert page.status_code == 200
    assert page.json()["total"] == 3
    assert page.json()["page"] == 2
    assert len(page.json()["items"]) == 1


def test_admin_and_manager_permissions(client, database_session):
    admin = account(database_session, UserRole.ADMIN, "Admin")
    manager = account(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager")
    resident_user = account(database_session, UserRole.RESIDENT)
    created = create(client, manager, resident_user)
    assert created.status_code == 201
    resident_id = created.json()["id"]

    update_data = payload(resident_user.id, employee_id="EMP-UPDATED", department="Operations")
    update_data.pop("user_id")
    updated = client.put(f"/api/residents/{resident_id}", headers=headers(manager), json=update_data)
    assert updated.status_code == 200
    assert updated.json()["employee_id"] == "EMP-UPDATED"
    assert client.patch(f"/api/residents/{resident_id}/status", headers=headers(manager), json={"status": "Inactive"}).status_code == 200
    assert client.patch(f"/api/residents/{resident_id}/status", headers=headers(admin), json={"status": "On Leave"}).status_code == 200


def test_resident_only_sees_own_profile_and_cannot_modify(client, database_session):
    admin = account(database_session, UserRole.ADMIN, "Admin")
    own_user = account(database_session, UserRole.RESIDENT, "Own Resident")
    other_user = account(database_session, UserRole.RESIDENT, "Other Resident")
    own = create(client, admin, own_user).json()
    other = create(client, admin, other_user, employee_id="EMP-OTHER").json()
    own_headers = headers(own_user)

    assert client.get(f"/api/residents/{own['id']}", headers=own_headers).status_code == 200
    assert client.get(f"/api/residents/{other['id']}", headers=own_headers).status_code == 404
    listing = client.get("/api/residents", headers=own_headers).json()
    assert listing["total"] == 1
    assert listing["items"][0]["id"] == own["id"]
    update_data = payload(own_user.id)
    update_data.pop("user_id")
    assert client.put(f"/api/residents/{own['id']}", headers=own_headers, json=update_data).status_code == 403
    assert client.get("/api/residents/search", headers=own_headers).status_code == 403
