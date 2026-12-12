import pytest
from sqlalchemy.exc import IntegrityError

from app.models.property import Bed, Building, Floor, Room
from app.services.property import PropertyError, add_bed, add_floor, add_room


def building(db, **overrides):
    item = Building(name="North", building_code="N-1", address="Campus", total_floors=4, **overrides)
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
