import pytest
from datetime import date
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from app.models.property import Bed, Building, Floor, Room
from app.models import Allocation, ResidentProfile, User, UserRole
from app.core.security import create_access_token
from app.services.property import PropertyError, add_bed, add_floor, add_room, delete_bed, update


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
    values = {"floor_id": floor_id, "room_number": "101", "room_type": "Double", "capacity": 2,
              "amenities": [], "gender_policy": "Mixed", "status": "Available", "bed_numbers": ["A", "B"]}
    values.update(overrides)
    return add_room(db, values)


def admin_headers(db):
    user = User(full_name="Admin", email="properties-admin@example.test", hashed_password="x", role=UserRole.ADMIN)
    db.add(user)
    db.commit()
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def room_payload(floor_id, capacity=2, bed_numbers=None):
    return {
        "floor_id": floor_id,
        "room_number": "201",
        "room_type": "Double",
        "capacity": capacity,
        "bed_numbers": bed_numbers if bed_numbers is not None else ["A", "B"],
        "amenities": [],
        "gender_policy": "Mixed",
        "status": "Available",
    }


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


def test_floor_api_restricts_floor_numbers_to_building_capacity(client, database_session):
    headers = admin_headers(database_session)
    b = building(database_session, building_code="FLOOR-API", total_floors=2)
    floor(database_session, b.id)

    valid = client.post(
        "/api/properties/floors",
        headers=headers,
        json={"building_id": b.id, "floor_number": 1, "floor_name": "First"},
    )
    invalid = client.post(
        "/api/properties/floors",
        headers=headers,
        json={"building_id": b.id, "floor_number": 2, "floor_name": "Second"},
    )
    duplicate = client.post(
        "/api/properties/floors",
        headers=headers,
        json={"building_id": b.id, "floor_number": 1, "floor_name": "Duplicate"},
    )

    assert valid.status_code == 201
    assert invalid.status_code == 422
    assert invalid.json()["detail"] == "Floor number must be between 0 and 1 for this building"
    assert duplicate.status_code == 409
    assert database_session.query(Floor).filter_by(building_id=b.id).count() == 2


def test_room_creation_duplicate_capacity_and_floor_reference(database_session):
    b = building(database_session)
    f = floor(database_session, b.id)
    room(database_session, f.id)
    with pytest.raises(IntegrityError):
        database_session.add(Room(floor_id=f.id, room_number="101", room_type="Single", capacity=2,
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
    r = room(database_session, f.id, capacity=3)
    with pytest.raises(PropertyError, match="already exists"):
        add_bed(database_session, {"room_id": r.id, "bed_number": "A", "status": "Available"})
    add_bed(database_session, {"room_id": r.id, "bed_number": "C", "status": "Available"})
    with pytest.raises(PropertyError):
        add_bed(database_session, {"room_id": r.id, "bed_number": "D", "status": "Available"})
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
    own_bed, sibling_bed = sorted(first_room.beds, key=lambda bed: bed.bed_number)
    own_bed.status = "Occupied"
    second_building = building(database_session, name="Other", building_code="O-1")
    second_floor = floor(database_session, second_building.id)
    room(database_session, second_floor.id)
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


@pytest.mark.parametrize(
    ("capacity", "bed_numbers"),
    [(2, ["A", "B"]), (4, ["A", "B", "C", "D"])],
)
def test_room_api_creates_room_and_initial_beds_atomically(
    client: TestClient, database_session, capacity, bed_numbers
):
    headers = admin_headers(database_session)
    b = building(database_session, building_code="API-1")
    f = floor(database_session, b.id)

    response = client.post(
        "/api/properties/rooms",
        headers=headers,
        json=room_payload(f.id, capacity, bed_numbers),
    )

    assert response.status_code == 201
    assert response.json()["capacity"] == capacity
    created = database_session.query(Room).filter_by(room_number="201").one()
    assert {bed.bed_number for bed in created.beds} == set(bed_numbers)


@pytest.mark.parametrize(
    ("capacity", "bed_numbers"),
    [
        (1, ["A", "B"]),
        (5, ["A", "B"]),
        (2, ["A"]),
        (2, ["A", "B", "C"]),
        (2, ["A", "A"]),
        (4, ["A", "B", "C", "D", "E"]),
    ],
)
def test_room_api_rejects_invalid_capacity_or_initial_beds(
    client: TestClient, database_session, capacity, bed_numbers
):
    headers = admin_headers(database_session)
    b = building(database_session, building_code="API-2")
    f = floor(database_session, b.id)

    response = client.post(
        "/api/properties/rooms",
        headers=headers,
        json=room_payload(f.id, capacity, bed_numbers),
    )

    assert response.status_code == 422
    assert database_session.query(Room).filter_by(room_number="201").count() == 0


@pytest.mark.parametrize("capacity", [1, 5])
def test_room_model_constraint_rejects_capacity_outside_range(database_session, capacity):
    b = building(database_session, building_code=f"MODEL-{capacity}")
    f = floor(database_session, b.id)
    database_session.add(
        Room(
            floor_id=f.id,
            room_number="201",
            room_type="Double",
            capacity=capacity,
            amenities=[],
            gender_policy="Mixed",
            status="Available",
        )
    )

    with pytest.raises(IntegrityError):
        database_session.commit()
    database_session.rollback()


@pytest.mark.parametrize("capacity", [1, 5])
def test_room_service_rejects_capacity_outside_range(database_session, capacity):
    b = building(database_session, building_code=f"SERVICE-{capacity}")
    f = floor(database_session, b.id)

    with pytest.raises(PropertyError, match="between 2 and 4"):
        room(database_session, f.id, capacity=capacity)


def test_room_creation_rolls_back_if_initial_bed_insert_fails(database_session):
    b = building(database_session, building_code="ROLLBACK-1")
    f = floor(database_session, b.id)

    def reject_bed_insert(mapper, connection, bed):
        if bed.bed_number == "FAIL":
            raise IntegrityError("insert bed", {}, RuntimeError("simulated failure"))

    event.listen(Bed, "before_insert", reject_bed_insert)
    try:
        with pytest.raises(PropertyError, match="initial bed number"):
            add_room(database_session, room_payload(f.id, 2, ["A", "FAIL"]))
    finally:
        event.remove(Bed, "before_insert", reject_bed_insert)

    assert database_session.query(Room).filter_by(room_number="201").count() == 0


def test_capacity_cannot_be_reduced_below_registered_beds(database_session):
    b = building(database_session, building_code="CAPACITY-1")
    f = floor(database_session, b.id)
    r = room(database_session, f.id, capacity=3, bed_numbers=["A", "B", "C"])

    with pytest.raises(PropertyError, match="current registered-bed count"):
        update(database_session, Room, r.id, {"capacity": 2})
    for invalid_capacity in (1, 5):
        with pytest.raises(PropertyError, match="between 2 and 4"):
            update(database_session, Room, r.id, {"capacity": invalid_capacity})

    database_session.refresh(r)
    assert r.capacity == 3


def test_fifth_bed_is_rejected_by_service_and_api(client: TestClient, database_session):
    headers = admin_headers(database_session)
    b = building(database_session, building_code="FIFTH-1")
    f = floor(database_session, b.id)
    r = room(database_session, f.id, capacity=4, bed_numbers=["A", "B", "C", "D"])

    response = client.post(
        "/api/properties/beds",
        headers=headers,
        json={"room_id": r.id, "bed_number": "E", "status": "Available"},
    )

    assert response.status_code == 400
    assert "maximum registered-bed capacity" in response.json()["detail"]
    assert database_session.query(Bed).filter_by(room_id=r.id).count() == 4


def test_room_must_retain_two_beds_and_can_delete_when_three_remain(
    client: TestClient, database_session
):
    headers = admin_headers(database_session)
    b = building(database_session, building_code="DELETE-1")
    f = floor(database_session, b.id)
    r = room(database_session, f.id, capacity=3, bed_numbers=["A", "B", "C"])

    assert client.delete(f"/api/properties/beds/{r.beds[0].id}", headers=headers).status_code == 204
    remaining = database_session.query(Bed).filter_by(room_id=r.id).all()
    assert len(remaining) == 2
    response = client.delete(f"/api/properties/beds/{remaining[0].id}", headers=headers)
    assert response.status_code == 400
    assert response.json()["detail"] == "A room must retain at least two registered beds"
    assert database_session.query(Bed).filter_by(room_id=r.id).count() == 2


def test_occupied_bed_cannot_be_deleted(client: TestClient, database_session):
    headers = admin_headers(database_session)
    b = building(database_session, building_code="OCCUPIED-1")
    f = floor(database_session, b.id)
    r = room(database_session, f.id, capacity=3)
    r.beds[0].status = "Occupied"
    database_session.commit()

    response = client.delete(f"/api/properties/beds/{r.beds[0].id}", headers=headers)

    assert response.status_code == 400
    assert response.json()["detail"] == "Occupied beds cannot be deleted"
    assert database_session.query(Bed).filter_by(room_id=r.id).count() == 2


def test_bed_referenced_by_active_allocation_cannot_be_deleted(client: TestClient, database_session):
    headers = admin_headers(database_session)
    admin_id = database_session.query(User).filter_by(email="properties-admin@example.test").one().id
    resident_user = User(
        full_name="Resident",
        email="bed-allocation-resident@example.test",
        hashed_password="x",
        role=UserRole.RESIDENT,
    )
    database_session.add(resident_user)
    database_session.flush()
    resident = ResidentProfile(
        user_id=resident_user.id,
        employee_id="BED-ALLOC-1",
        phone_number="9876543210",
        department="Ops",
        designation="Resident",
        date_of_joining=date(2020, 1, 1),
        gender="Mixed",
        emergency_contact_name="Contact",
        emergency_contact_number="9876543211",
        address="Campus",
        status="Active",
    )
    database_session.add(resident)
    database_session.flush()
    b = building(database_session, building_code="ALLOCATED-1")
    f = floor(database_session, b.id)
    r = room(database_session, f.id, capacity=3)
    target_bed = r.beds[0]
    database_session.add(
        Allocation(
            resident_id=resident.id,
            bed_id=target_bed.id,
            check_in_date=date(2026, 1, 1),
            expected_check_out_date=date(2027, 1, 1),
            status="Active",
            allocated_by=admin_id,
        )
    )
    database_session.commit()

    response = client.delete(f"/api/properties/beds/{target_bed.id}", headers=headers)

    assert response.status_code == 400
    assert response.json()["detail"] == "A bed assigned to an active allocation cannot be deleted"
