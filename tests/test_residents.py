from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.models import AuditLog, Building, BuildingBillingAssignment, ResidentOnboardingAssignment, User, UserRole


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
    manager = account(database_session, UserRole.ADMIN, "Admin")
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
    manager = account(database_session, UserRole.ADMIN, "Manager")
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


def test_employee_department_and_status_filters_work_independently_and_together(client, database_session):
    manager = account(database_session, UserRole.ADMIN, "Manager")
    profiles = (
        ("Resident One", "102", "IT", "Active"),
        ("Resident Two", "EMP-103", "IT Operations", "Inactive"),
        ("Resident Three", "EMP-104", "Finance", "Active"),
    )
    for name, employee_id, department, status in profiles:
        resident_user = account(database_session, UserRole.RESIDENT, name)
        response = create(
            client,
            manager,
            resident_user,
            employee_id=employee_id,
            department=department,
        )
        assert response.status_code == 201
        if status != "Active":
            client.patch(
                f"/api/residents/{response.json()['id']}/status",
                headers=headers(manager),
                json={"status": status},
            )

    by_employee_id = client.get(
        "/api/residents", params={"q": "102"}, headers=headers(manager)
    ).json()
    by_department = client.get(
        "/api/residents", params={"department": "IT"}, headers=headers(manager)
    ).json()
    by_status = client.get(
        "/api/residents", params={"status": "Active"}, headers=headers(manager)
    ).json()
    combined = client.get(
        "/api/residents",
        params={"q": "102", "department": "IT", "status": "Active"},
        headers=headers(manager),
    ).json()
    unfiltered = client.get("/api/residents", headers=headers(manager)).json()

    assert by_employee_id["total"] == 1
    assert by_employee_id["items"][0]["employee_id"] == "102"
    assert by_department["total"] == 2
    assert by_status["total"] == 2
    assert combined["total"] == 1
    assert combined["items"][0]["employee_id"] == "102"
    assert unfiltered["total"] == 3


def test_eligible_resident_accounts_are_listed_only_for_staff(client, database_session):
    admin = account(database_session, UserRole.ADMIN, "Admin")
    manager = account(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager")
    unlinked = account(database_session, UserRole.RESIDENT, "Unlinked Resident")
    linked = account(database_session, UserRole.RESIDENT, "Linked Resident")
    assert create(client, admin, linked).status_code == 201

    response = client.get("/api/residents/eligible-users", headers=headers(admin))

    assert response.status_code == 200
    assert response.json() == [{"id": unlinked.id, "full_name": unlinked.full_name}]
    created = create(
        client,
        admin,
        unlinked,
        employee_id="102",
        department="IT",
    )
    assert created.status_code == 201
    matching_profile = client.get(
        "/api/residents",
        params={"q": "102", "department": "IT", "status": "Active"},
        headers=headers(admin),
    ).json()
    assert matching_profile["total"] == 1
    assert matching_profile["items"][0]["id"] == created.json()["id"]
    assert client.get(
        "/api/residents/eligible-users", headers=headers(unlinked)
    ).status_code == 403


def test_admin_and_manager_permissions(client, database_session):
    admin = account(database_session, UserRole.ADMIN, "Admin")
    manager = account(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager")
    resident_user = account(database_session, UserRole.RESIDENT)
    created = create(client, admin, resident_user)
    assert created.status_code == 201
    resident_id = created.json()["id"]

    update_data = payload(resident_user.id, employee_id="EMP-UPDATED", department="Operations")
    update_data.pop("user_id")
    updated = client.put(f"/api/residents/{resident_id}", headers=headers(manager), json=update_data)
    assert updated.status_code == 404
    updated = client.put(f"/api/residents/{resident_id}", headers=headers(admin), json=update_data)
    assert updated.status_code == 200
    assert updated.json()["employee_id"] == "EMP-UPDATED"
    assert client.patch(f"/api/residents/{resident_id}/status", headers=headers(manager), json={"status": "Inactive"}).status_code == 404
    assert client.patch(f"/api/residents/{resident_id}/status", headers=headers(admin), json={"status": "On Leave"}).status_code == 200


def test_admin_onboarding_creates_building_assignment_and_audit_events(client, database_session):
    admin = account(database_session, UserRole.ADMIN, "Onboarding Admin")
    resident_user = account(database_session, UserRole.RESIDENT, "New Resident")
    building = Building(name="North", building_code="ON-1", address="Campus", total_floors=1)
    database_session.add(building)
    database_session.commit()

    response = create(client, admin, resident_user, building_id=building.id)
    assert response.status_code == 201
    assignment = database_session.query(ResidentOnboardingAssignment).filter_by(user_id=resident_user.id).one()
    assert assignment.building_id == building.id
    events = database_session.query(AuditLog).filter(AuditLog.entity_type.in_(["resident", "onboarding_assignment"])).all()
    assert {event.entity_type for event in events} == {"resident", "onboarding_assignment"}
    assert {event.actor_user_id for event in events} == {admin.id}


def test_manager_only_sees_and_onboards_users_preassigned_to_assigned_building(client, database_session):
    admin = account(database_session, UserRole.ADMIN, "Scope Admin")
    manager = account(database_session, UserRole.ACCOMMODATION_MANAGER, "Scope Manager")
    user_in_scope = account(database_session, UserRole.RESIDENT, "In Scope")
    user_out_of_scope = account(database_session, UserRole.RESIDENT, "Out Of Scope")
    first = Building(name="Assigned", building_code="ON-2", address="A", total_floors=1)
    second = Building(name="Other", building_code="ON-3", address="B", total_floors=1)
    database_session.add_all([first, second])
    database_session.flush()
    database_session.add(BuildingBillingAssignment(manager_id=manager.id, building_id=first.id, assigned_by=admin.id))
    database_session.commit()

    assigned_one = client.post("/api/residents/onboarding-assignments", headers=headers(admin), json={"user_id": user_in_scope.id, "building_id": first.id})
    assigned_two = client.post("/api/residents/onboarding-assignments", headers=headers(admin), json={"user_id": user_out_of_scope.id, "building_id": second.id})
    assert assigned_one.status_code == assigned_two.status_code == 201
    manager_headers = headers(manager)
    assert client.get("/api/residents/eligible-users", headers=manager_headers).status_code == 403
    assert client.get(f"/api/residents/eligible-users?building_id={second.id}", headers=manager_headers).status_code == 404
    eligible = client.get(f"/api/residents/eligible-users?building_id={first.id}", headers=manager_headers)
    assert eligible.status_code == 200
    assert [user["id"] for user in eligible.json()] == [user_in_scope.id]

    assert create(client, manager, user_out_of_scope, building_id=second.id).status_code == 404
    assert create(client, manager, user_in_scope, building_id=first.id).status_code == 201


def test_unauthorized_eligible_user_access_and_duplicate_onboarding(client, database_session):
    admin = account(database_session, UserRole.ADMIN, "Admin")
    resident_user = account(database_session, UserRole.RESIDENT, "Eligible")
    assert client.get("/api/residents/eligible-users", headers=headers(resident_user)).status_code == 403
    building = Building(name="South", building_code="ON-4", address="Campus", total_floors=1)
    database_session.add(building)
    database_session.commit()
    data = {"user_id": resident_user.id, "building_id": building.id}
    assert client.post("/api/residents/onboarding-assignments", headers=headers(admin), json=data).status_code == 201
    assert client.post("/api/residents/onboarding-assignments", headers=headers(admin), json=data).status_code == 409
    assert create(client, admin, resident_user, building_id=building.id).status_code == 201
    assert create(client, admin, resident_user, building_id=building.id).status_code == 409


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
