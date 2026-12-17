from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from datetime import date

from app.models import Bed, Building, BuildingBillingAssignment, Floor, ResidentProfile, Room, User, UserRole
from app.models import Allocation


def make_user(db: Session, role: UserRole, name: str) -> User:
    user = User(full_name=name, email=f"{name.lower().replace(' ','.')}@maintenance.test", hashed_password="x", role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def make_resident(db: Session, name: str) -> ResidentProfile:
    user = make_user(db, UserRole.RESIDENT, name)
    profile = ResidentProfile(
        user_id=user.id, employee_id=f"M-{user.id}", phone_number="9876543210",
        department="Facilities", designation="Resident", date_of_joining=date(2020, 1, 1),
        gender="Other", emergency_contact_name="Contact", emergency_contact_number="9876543211",
        address="Campus", status="Active",
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def make_location(db: Session):
    count = db.query(Building).count() + 1
    building = Building(name=f"Building {count}", building_code=f"M-{count}", address="Campus", total_floors=1, status="Active")
    db.add(building)
    db.flush()
    floor = Floor(building_id=building.id, floor_number=0, floor_name="Ground")
    db.add(floor)
    db.flush()
    room = Room(floor_id=floor.id, room_number=f"MR-{count}", room_type="Shared", capacity=2, amenities=[], gender_policy="Mixed", status="Available")
    db.add(room)
    db.flush()
    bed = Bed(room_id=room.id, bed_number=f"MB-{count}", status="Available")
    db.add(bed)
    db.commit()
    db.refresh(building)
    db.refresh(room)
    db.refresh(bed)
    return building, floor, room, bed


def assign_manager(db, manager, *buildings):
    for building in buildings:
        db.add(BuildingBillingAssignment(manager_id=manager.id, building_id=building.id, assigned_by=manager.id))
    db.commit()


def headers(user: User):
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def allocate(db, resident, building, room, bed):
    db.add(Allocation(resident_id=resident.id, bed_id=bed.id, check_in_date=date(2025,1,1),
                      expected_check_out_date=date(2027,1,1), status="Active", allocated_by=resident.user_id))
    bed.status = "Occupied"
    db.commit()


def request_body(building, room=None, bed=None, **changes):
    body = {
        "title": "Leaking tap",
        "description": "The bathroom tap is leaking continuously.",
        "category": "Plumbing",
        "priority": "High",
        "building_id": building.id,
        "room_id": room.id if room else None,
        "bed_id": bed.id if bed else None,
    }
    body.update(changes)
    return body


def test_resident_creates_request_and_event_history_is_saved(client: TestClient, database_session: Session):
    resident = make_resident(database_session, "Resident One")
    building, _, room, bed = make_location(database_session)
    allocate(database_session, resident, building, room, bed)
    response = client.post("/api/maintenance", headers=headers(resident.user), json=request_body(building, room, bed))

    assert response.status_code == 201
    body = response.json()
    assert body["reported_by"] == resident.id
    assert body["status"] == "Open"
    assert body["building_name"] == building.name
    assert body["room_number"] == room.room_number
    assert body["bed_number"] == bed.bed_number
    assert [event["event_type"] for event in body["history"]] == ["Created"]
    notifications = client.get("/api/notifications", headers=headers(resident.user)).json()
    assert [item["title"] for item in notifications["items"]] == ["Maintenance request submitted"]


def test_resident_location_is_derived_from_active_allocation(client: TestClient, database_session: Session):
    resident = make_resident(database_session, "Resident Location")
    building, floor, room, bed = make_location(database_session)
    allocate(database_session, resident, building, room, bed)
    response = client.get("/api/maintenance/my-location", headers=headers(resident.user))
    assert response.status_code == 200
    assert response.json() == {
        "available": True,
        "building": {"id": building.id, "name": building.name},
        "floor": {"id": floor.id, "name": floor.floor_name},
        "room": {"id": room.id, "number": room.room_number},
        "bed": {"id": bed.id, "number": bed.bed_number},
    }


def test_resident_without_allocation_cannot_report_an_issue(client: TestClient, database_session: Session):
    resident = make_resident(database_session, "Unassigned Resident")
    building, _, room, _ = make_location(database_session)
    location = client.get("/api/maintenance/my-location", headers=headers(resident.user))
    response = client.post("/api/maintenance", headers=headers(resident.user), json=request_body(building, room))
    assert location.status_code == 200
    assert location.json()["available"] is False
    assert "onboarding" in location.json()["message"].lower()
    assert response.status_code == 403


def test_resident_cannot_report_another_building(client: TestClient, database_session: Session):
    resident = make_resident(database_session, "Scoped Resident")
    building, _, room, bed = make_location(database_session)
    other_building, _, other_room, _ = make_location(database_session)
    allocate(database_session, resident, building, room, bed)
    response = client.post("/api/maintenance", headers=headers(resident.user), json=request_body(other_building, other_room))
    assert response.status_code == 403


def test_resident_cannot_read_another_residents_request(client: TestClient, database_session: Session):
    resident = make_resident(database_session, "Resident One")
    other = make_resident(database_session, "Resident Two")
    building, _, room, bed = make_location(database_session)
    allocate(database_session, other, building, room, bed)
    created = client.post("/api/maintenance", headers=headers(other.user), json=request_body(building, room)).json()

    assert client.get(f"/api/maintenance/{created['id']}", headers=headers(resident.user)).status_code == 404
    assert client.get("/api/maintenance", headers=headers(resident.user)).json()["total"] == 0
    assert client.get("/api/maintenance/my-requests", headers=headers(other.user)).json()["total"] == 1


def test_manager_filters_and_paginates_all_authorized_requests(client: TestClient, database_session: Session):
    manager = make_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager User")
    residents = [make_resident(database_session, f"Resident {index}") for index in range(3)]
    building, _, room, _ = make_location(database_session)
    assign_manager(database_session, manager, building)
    for index, resident in enumerate(residents):
        response = client.post("/api/maintenance", headers=headers(manager), json=request_body(
            building, room, reported_by=resident.id, category="Electrical" if index == 0 else "Plumbing"
        ))
        assert response.status_code == 201

    filtered = client.get("/api/maintenance?category=Electrical&building_id=1&page=1&page_size=1", headers=headers(manager))
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    paged = client.get("/api/maintenance?page=2&page_size=2", headers=headers(manager))
    assert paged.json()["total"] == 3
    assert paged.json()["page"] == 2
    assert len(paged.json()["items"]) == 1


def test_room_and_bed_must_match_the_selected_building_hierarchy(client: TestClient, database_session: Session):
    manager = make_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager User")
    resident = make_resident(database_session, "Resident One")
    first, _, first_room, first_bed = make_location(database_session)
    second, _, second_room, second_bed = make_location(database_session)
    assign_manager(database_session, manager, first, second)
    bad_room = client.post("/api/maintenance", headers=headers(manager), json=request_body(first, second_room, reported_by=resident.id))
    bad_bed = client.post("/api/maintenance", headers=headers(manager), json=request_body(first, first_room, second_bed, reported_by=resident.id))
    bad_bed_room = client.post("/api/maintenance", headers=headers(manager), json=request_body(first, first_room, first_bed, reported_by=resident.id, bed_id=second_bed.id))
    assert bad_room.status_code == 422
    assert bad_bed.status_code == 422
    assert bad_bed_room.status_code == 422


def test_resident_cannot_assign_and_assignee_must_be_manager_or_admin(client: TestClient, database_session: Session):
    admin = make_user(database_session, UserRole.ADMIN, "Admin User")
    manager = make_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager User")
    resident = make_resident(database_session, "Resident One")
    building, _, room, bed = make_location(database_session)
    allocate(database_session, resident, building, room, bed)
    assign_manager(database_session, manager, building)
    created = client.post("/api/maintenance", headers=headers(resident.user), json=request_body(building)).json()

    denied = client.patch(f"/api/maintenance/{created['id']}/assign", headers=headers(resident.user), json={"assigned_to": manager.id})
    denied_status = client.patch(f"/api/maintenance/{created['id']}/status", headers=headers(resident.user), json={"status": "Closed"})
    invalid_assignee = client.patch(f"/api/maintenance/{created['id']}/assign", headers=headers(admin), json={"assigned_to": resident.user_id})
    assigned = client.patch(f"/api/maintenance/{created['id']}/assign", headers=headers(manager), json={"assigned_to": manager.id, "notes": "Assigned to facilities"})
    assert denied.status_code == 403
    assert denied_status.status_code == 403
    assert invalid_assignee.status_code == 422
    assert assigned.status_code == 200
    assert assigned.json()["status"] == "Assigned"


def test_invalid_transitions_and_resolution_notes_are_enforced(client: TestClient, database_session: Session):
    admin = make_user(database_session, UserRole.ADMIN, "Admin User")
    manager = make_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager User")
    resident = make_resident(database_session, "Resident One")
    building, _, room, bed = make_location(database_session)
    allocate(database_session, resident, building, room, bed)
    assign_manager(database_session, manager, building)
    created = client.post("/api/maintenance", headers=headers(resident.user), json=request_body(building)).json()

    invalid = client.patch(f"/api/maintenance/{created['id']}/status", headers=headers(manager), json={"status": "In Progress"})
    assigned = client.patch(f"/api/maintenance/{created['id']}/assign", headers=headers(manager), json={"assigned_to": manager.id})
    in_progress = client.patch(f"/api/maintenance/{created['id']}/status", headers=headers(manager), json={"status": "In Progress"})
    missing_notes = client.patch(f"/api/maintenance/{created['id']}/status", headers=headers(admin), json={"status": "Resolved"})
    resolved = client.patch(f"/api/maintenance/{created['id']}/status", headers=headers(manager), json={"status": "Resolved", "resolution_notes": "Replaced the tap cartridge."})

    assert invalid.status_code == 409
    assert assigned.status_code == 200
    assert in_progress.status_code == 200
    assert missing_notes.status_code == 422
    assert resolved.status_code == 200
    assert resolved.json()["resolved_at"] is not None


def test_room_overview_groups_requests_filters_and_scopes_buildings(
    client: TestClient, database_session: Session
):
    admin = make_user(database_session, UserRole.ADMIN, "Overview Admin")
    manager = make_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Overview Manager")
    resident = make_resident(database_session, "Overview Resident")
    first_building, _, first_room, first_bed = make_location(database_session)
    second_building, _, second_room, _ = make_location(database_session)
    assign_manager(database_session, manager, first_building)

    first_request = client.post(
        "/api/maintenance",
        headers=headers(admin),
        json=request_body(first_building, first_room, first_bed, reported_by=resident.id),
    ).json()
    urgent_request = client.post(
        "/api/maintenance",
        headers=headers(admin),
        json=request_body(
            first_building,
            first_room,
            first_bed,
            reported_by=resident.id,
            priority="Urgent",
        ),
    ).json()
    client.post(
        "/api/maintenance",
        headers=headers(admin),
        json=request_body(second_building, second_room, reported_by=resident.id),
    )
    assigned = client.patch(
        f"/api/maintenance/{urgent_request['id']}/assign",
        headers=headers(admin),
        json={"assigned_to": admin.id},
    )
    assert assigned.status_code == 200

    paged = client.get(
        "/api/maintenance/rooms-overview?page=1&page_size=1",
        headers=headers(admin),
    )
    assert paged.status_code == 200
    assert paged.json()["total"] == 2
    assert paged.json()["pages"] == 2
    first_room_result = paged.json()["items"][0]
    assert first_room_result["room_id"] == first_room.id
    assert first_room_result["unresolved_request_count"] == 2
    assert first_room_result["highest_unresolved_priority"] == "Urgent"
    assert first_room_result["maintenance_status"] == "Assigned"
    assert first_room_result["requests"][0]["assigned_staff_name"] == admin.full_name

    filtered = client.get(
        "/api/maintenance/rooms-overview?maintenance_status=Assigned&priority=Urgent",
        headers=headers(admin),
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert [item["id"] for item in filtered.json()["items"][0]["requests"]] == [urgent_request["id"]]

    scoped = client.get("/api/maintenance/rooms-overview", headers=headers(manager))
    assert scoped.status_code == 200
    assert {item["building_id"] for item in scoped.json()["items"]} == {first_building.id}
    forbidden_building = client.get(
        f"/api/maintenance/rooms-overview?building_id={second_building.id}",
        headers=headers(manager),
    )
    assert forbidden_building.status_code == 404
