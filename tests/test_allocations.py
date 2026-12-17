from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.models import Allocation, Bed, Building, BuildingBillingAssignment, Floor, ResidentProfile, Room, User, UserRole


def make_user(db: Session, role: UserRole, label: str) -> User:
    user = User(full_name=label, email=f"{label.lower().replace(' ','.')}@alloc.test", hashed_password="x", role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def make_resident(db: Session, label: str, gender: str = "Female") -> ResidentProfile:
    user = make_user(db, UserRole.RESIDENT, label)
    profile = ResidentProfile(
        user_id=user.id,
        employee_id=f"E-{user.id}",
        phone_number="9876543210",
        department="Operations",
        designation="Staff",
        date_of_joining=date(2020, 1, 1),
        gender=gender,
        emergency_contact_name="Contact Name",
        emergency_contact_number="9876543211",
        address="Campus",
        status="Active",
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def make_room(db: Session, *, gender_policy="Mixed", status="Available", capacity=3, bed_count=2):
    building = Building(name=f"Building {db.query(Building).count()+1}", building_code=f"B-{db.query(Building).count()+1}", address="Campus", total_floors=1, status="Active")
    db.add(building)
    db.flush()
    floor = Floor(building_id=building.id, floor_number=0, floor_name="Ground")
    db.add(floor)
    db.flush()
    room = Room(floor_id=floor.id, room_number=f"R-{db.query(Room).count()+1}", room_type="Shared", capacity=capacity, amenities=[], gender_policy=gender_policy, status=status)
    db.add(room)
    db.flush()
    beds = [Bed(room_id=room.id, bed_number=f"{room.room_number}-{i+1}", status="Available") for i in range(bed_count)]
    db.add_all(beds)
    db.commit()
    for bed in beds:
        db.refresh(bed)
    return building, floor, room, beds


def assign_manager(db, manager, building):
    db.add(BuildingBillingAssignment(manager_id=manager.id, building_id=building.id, assigned_by=manager.id))
    db.commit()


def auth(user: User):
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def create_payload(resident: ResidentProfile, bed: Bed, **overrides):
    values = {
        "resident_id": resident.id,
        "bed_id": bed.id,
        "check_in_date": "2025-01-01",
        "expected_check_out_date": "2027-01-01",
        "allocation_notes": "Initial allocation",
    }
    values.update(overrides)
    return values


def allocate(client: TestClient, operator: User, resident: ResidentProfile, bed: Bed, **overrides):
    return client.post("/api/allocations", headers=auth(operator), json=create_payload(resident, bed, **overrides))


def test_create_allocation_and_available_beds(client, database_session):
    admin = make_user(database_session, UserRole.ADMIN, "Admin User")
    resident = make_resident(database_session, "Resident One")
    building, floor, room, beds = make_room(database_session)

    response = allocate(client, admin, resident, beds[0])

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "Active"
    assert body["building_name"] == building.name
    assert body["floor_name"] == floor.floor_name
    assert body["room_number"] == room.room_number
    available = client.get("/api/allocations/available-beds", headers=auth(admin))
    assert available.status_code == 200
    assert [item["bed_id"] for item in available.json()] == [beds[1].id]
    notifications = client.get("/api/notifications", headers=auth(resident.user)).json()
    assert [item["title"] for item in notifications["items"]] == ["Check-in recorded"]


def test_active_bed_and_resident_constraints(client, database_session):
    manager = make_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager User")
    resident = make_resident(database_session, "Resident One")
    building, _, _, beds = make_room(database_session)
    assign_manager(database_session, manager, building)
    assert allocate(client, manager, resident, beds[0]).status_code == 201
    assert allocate(client, manager, make_resident(database_session, "Resident Two"), beds[0]).status_code == 409
    assert allocate(client, manager, resident, beds[1]).status_code == 409

    # Partial unique indexes remain the final guard if concurrent requests pass service checks.
    database_session.add(Allocation(
        resident_id=resident.id, bed_id=beds[1].id, check_in_date=date(2025, 1, 1),
        expected_check_out_date=date(2027, 1, 1), status="Active", allocated_by=manager.id,
    ))
    with pytest.raises(IntegrityError):
        database_session.commit()
    database_session.rollback()
    other = make_resident(database_session, "Resident Three")
    database_session.add(Allocation(
        resident_id=other.id, bed_id=beds[0].id, check_in_date=date(2025, 1, 1),
        expected_check_out_date=date(2027, 1, 1), status="Active", allocated_by=manager.id,
    ))
    with pytest.raises(IntegrityError):
        database_session.commit()
    database_session.rollback()


def test_unavailable_bed_room_maintenance_and_gender_policy(client, database_session):
    admin = make_user(database_session, UserRole.ADMIN, "Admin User")
    resident = make_resident(database_session, "Resident One")
    _, _, _, beds = make_room(database_session)
    beds[0].status = "Maintenance"
    database_session.commit()
    assert allocate(client, admin, resident, beds[0]).status_code == 409

    _, _, maintenance_room, maintenance_beds = make_room(database_session, status="Under Maintenance")
    assert allocate(client, admin, resident, maintenance_beds[0]).status_code == 409
    _, _, _, male_beds = make_room(database_session, gender_policy="Male")
    assert allocate(client, admin, resident, male_beds[0]).status_code == 409


def test_invalid_dates_are_rejected(client, database_session):
    admin = make_user(database_session, UserRole.ADMIN, "Admin User")
    resident = make_resident(database_session, "Resident One")
    _, _, _, beds = make_room(database_session)
    bad_order = allocate(client, admin, resident, beds[0], check_in_date="2026-05-02", expected_check_out_date="2026-05-01")
    assert bad_order.status_code == 422
    created = allocate(client, admin, resident, beds[0]).json()
    invalid_checkout = client.post(f"/api/allocations/{created['id']}/checkout", headers=auth(admin), json={"actual_check_out_date": "2024-12-31"})
    assert invalid_checkout.status_code == 422


def test_invalid_or_inactive_resident_profiles_cannot_be_allocated(client, database_session):
    admin = make_user(database_session, UserRole.ADMIN, "Admin User")
    resident = make_resident(database_session, "Resident One")
    _, _, _, beds = make_room(database_session)
    invalid = client.post("/api/allocations", headers=auth(admin), json={**create_payload(resident, beds[0]), "resident_id": 9999})
    assert invalid.status_code == 404
    resident.user.is_active = False
    database_session.commit()
    inactive = allocate(client, admin, resident, beds[0])
    assert inactive.status_code == 409


def test_checkout_and_repeated_checkout(client, database_session):
    admin = make_user(database_session, UserRole.ADMIN, "Admin User")
    resident = make_resident(database_session, "Resident One")
    _, _, _, beds = make_room(database_session)
    created = allocate(client, admin, resident, beds[0]).json()
    response = client.post(f"/api/allocations/{created['id']}/checkout", headers=auth(admin), json={"actual_check_out_date": "2026-01-15"})
    assert response.status_code == 200
    assert response.json()["status"] == "Completed"
    database_session.refresh(beds[0])
    assert beds[0].status == "Available"
    repeated = client.post(f"/api/allocations/{created['id']}/checkout", headers=auth(admin), json={})
    assert repeated.status_code == 409


def test_cancel_allocation_makes_bed_available(client, database_session):
    admin = make_user(database_session, UserRole.ADMIN, "Admin User")
    resident = make_resident(database_session, "Resident One")
    _, _, _, beds = make_room(database_session)
    created = allocate(client, admin, resident, beds[0]).json()

    response = client.post(f"/api/allocations/{created['id']}/cancel", headers=auth(admin))

    assert response.status_code == 200
    assert response.json()["status"] == "Cancelled"
    assert response.json()["actual_check_out_date"] == date.today().isoformat()
    database_session.refresh(beds[0])
    assert beds[0].status == "Available"
    repeated = client.post(f"/api/allocations/{created['id']}/cancel", headers=auth(admin))
    assert repeated.status_code == 409


def test_transfer_preserves_history_and_failed_transfer_rolls_back(client, database_session, monkeypatch):
    from app.services import allocations as allocation_service

    admin = make_user(database_session, UserRole.ADMIN, "Admin User")
    resident = make_resident(database_session, "Resident One")
    _, _, _, beds = make_room(database_session)
    previous = allocate(client, admin, resident, beds[0]).json()
    transfer_data = {"new_bed_id": beds[1].id, "check_in_date": "2026-02-01", "expected_check_out_date": "2027-01-01", "allocation_notes": "Moved closer to office"}
    transferred = client.post(f"/api/allocations/{previous['id']}/transfer", headers=auth(admin), json=transfer_data)
    assert transferred.status_code == 201
    new_allocation = transferred.json()
    assert new_allocation["transferred_from_id"] == previous["id"]
    history = client.get(f"/api/allocations/resident/{resident.id}", headers=auth(admin)).json()
    assert len(history) == 2
    assert {item["status"] for item in history} == {"Active", "Completed"}

    other_resident = make_resident(database_session, "Resident Two")
    _, _, _, target_beds = make_room(database_session)
    original = allocate(client, admin, other_resident, target_beds[0]).json()
    def reject_commit(db):
        raise allocation_service.AllocationError("simulated failure", 409)
    monkeypatch.setattr(allocation_service, "_commit", reject_commit)
    failed = client.post(f"/api/allocations/{original['id']}/transfer", headers=auth(admin), json={"new_bed_id": target_beds[1].id, "check_in_date": "2026-02-01", "expected_check_out_date": "2027-01-01"})
    assert failed.status_code == 409
    database_session.expire_all()
    assert database_session.get(Allocation, original["id"]).status == "Active"
    assert database_session.get(Bed, target_beds[0].id).status == "Occupied"
    assert database_session.get(Bed, target_beds[1].id).status == "Available"


def test_resident_only_reads_own_allocations_and_cannot_mutate(client, database_session):
    admin = make_user(database_session, UserRole.ADMIN, "Admin User")
    resident = make_resident(database_session, "Resident One")
    other = make_resident(database_session, "Resident Two")
    _, _, _, beds = make_room(database_session)
    allocation = allocate(client, admin, resident, beds[0]).json()
    own_headers = auth(resident.user)
    assert client.get("/api/allocations", headers=own_headers).json()["total"] == 1
    assert client.get(f"/api/allocations/{allocation['id']}", headers=own_headers).status_code == 200
    assert client.get(f"/api/allocations/resident/{other.id}", headers=own_headers).status_code == 404
    assert client.post(f"/api/allocations/{allocation['id']}/checkout", headers=own_headers, json={}).status_code == 403
    assert client.post(f"/api/allocations/{allocation['id']}/transfer", headers=own_headers, json={"new_bed_id": beds[1].id, "check_in_date": "2026-02-01", "expected_check_out_date": "2027-01-01"}).status_code == 403
    assert client.post("/api/allocations", headers=own_headers, json=create_payload(other, beds[1])).status_code == 403
    assert client.get("/api/allocations/available-beds", headers=own_headers).status_code == 403


def test_room_capacity_overflow_is_not_available(client, database_session):
    admin = make_user(database_session, UserRole.ADMIN, "Admin User")
    _, _, _, _ = make_room(database_session, capacity=2, bed_count=3)
    response = client.get("/api/allocations/available-beds", headers=auth(admin))
    assert response.status_code == 200
    assert response.json() == []
