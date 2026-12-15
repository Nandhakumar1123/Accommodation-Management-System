import pytest
from datetime import date
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.models.property import Bed, Building, Floor, Room
from app.models import Allocation, ResidentProfile, User, UserRole
from app.core.security import create_access_token
from app.services.property import PropertyError, add_bed, add_floor, add_room


def building(db, **overrides):
    values = {"name": "North", "building_code": "N-1", "address": "Campus", "total_floors": 4}
    values.update(overrides)
    item = Building(**values)
    db.add(item)
    db.commit()
    return item


def floor(db, building_id, **overrides):
    return add_floor(db, {"building_id": building_id, "floor_number": 0, "floor_name": "Ground", **overrides})


def room(db, floor_id, **overrides):
    return add_room(db, {"floor_id": floor_id, "room_number": "101", "room_type": "Double", "capacity": 2,
                         "amenities": [], "gender_policy": "Mixed", "status": "Available", **overrides})


def test_building_unique_code(database_session):
    building(database_session)
    with pytest.raises(IntegrityError):
        database_session.add(Building(name="South", building_code="N-1", address="Campus", total_floors=2))
        database_session.commit()
    database_session.rollback()


def test_floor_creation_duplicate_and_invalid_building(database_session):
    b = building(database_session)
    floor(database_session, b.id)
    with pytest.raises(PropertyError):
        floor(database_session, b.id)
    with pytest.raises(PropertyError):
        floor(database_session, 999)


def test_room_creation_duplicate_capacity_and_floor_reference(database_session):
    b = building(database_session)
    f = floor(database_session, b.id)
    room(database_session, f.id)
    with pytest.raises(IntegrityError):
        database_session.add(Room(floor_id=f.id, room_number="101", room_type="Single", capacity=1,
                                  amenities=[], gender_policy="Mixed", status="Available"))
        database_session.commit()
    database_session.rollback()
    with pytest.raises(PropertyError):
        room(database_session, f.id, capacity=0)
    with pytest.raises(PropertyError):
        room(database_session, 999, room_number="202")


def test_bed_capacity_duplicate_and_room_reference(database_session):
    b = building(database_session)
    f = floor(database_session, b.id)
    r = room(database_session, f.id)
    add_bed(database_session, {"room_id": r.id, "bed_number": "A", "status": "Available"})
    with pytest.raises(IntegrityError):
        database_session.add(Bed(room_id=r.id, bed_number="A", status="Available"))
        database_session.commit()
    database_session.rollback()
    add_bed(database_session, {"room_id": r.id, "bed_number": "B", "status": "Available"})
    with pytest.raises(PropertyError):
        add_bed(database_session, {"room_id": r.id, "bed_number": "C", "status": "Available"})
    with pytest.raises(PropertyError):
        add_bed(database_session, {"room_id": 999, "bed_number": "A", "status": "Available"})


def test_resident_property_reads_are_limited_to_active_allocation(client: TestClient, database_session):
    user = User(full_name="Resident", email="property-resident@example.test", hashed_password="x", role=UserRole.RESIDENT)
    database_session.add(user); database_session.flush()
    profile = ResidentProfile(user_id=user.id, employee_id="P-1", phone_number="9876543210", department="Ops",
        designation="Staff", date_of_joining=date(2020,1,1), gender="Other", emergency_contact_name="Contact",
        emergency_contact_number="9876543211", address="Campus", status="Active")
    database_session.add(profile); database_session.flush()
    first_building = building(database_session, name="Assigned", building_code="A-1")
    first_floor = floor(database_session, first_building.id)
    first_room = room(database_session, first_floor.id)
    own_bed = add_bed(database_session, {"room_id": first_room.id, "bed_number": "A", "status": "Occupied"})
    sibling_bed = add_bed(database_session, {"room_id": first_room.id, "bed_number": "B", "status": "Available"})
    second_building = building(database_session, name="Other", building_code="O-1")
    second_floor = floor(database_session, second_building.id)
    second_room = room(database_session, second_floor.id)
    add_bed(database_session, {"room_id": second_room.id, "bed_number": "A", "status": "Available"})
    database_session.add(Allocation(resident_id=profile.id, bed_id=own_bed.id, check_in_date=date(2025,1,1),
        expected_check_out_date=date(2027,1,1), status="Active", allocated_by=user.id))
    database_session.commit()
    headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}

    assert [item["id"] for item in client.get("/api/properties/buildings", headers=headers).json()] == [first_building.id]
    assert client.get(f"/api/properties/beds?room_id={first_room.id}", headers=headers).json()[0]["id"] == own_bed.id
    assert client.get(f"/api/properties/beds/{sibling_bed.id}", headers=headers).status_code == 404
    hierarchy = client.get("/api/properties/hierarchy", headers=headers).json()
    assert len(hierarchy) == 1
    assert [item["id"] for item in hierarchy[0]["floors"][0]["rooms"][0]["beds"]] == [own_bed.id]
