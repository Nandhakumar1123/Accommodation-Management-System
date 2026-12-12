from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.models.property import Building, Floor, Room, Bed

class PropertyError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message, self.status_code = message, status_code

def save(db: Session, obj):
    try:
        db.add(obj); db.commit(); db.refresh(obj); return obj
    except IntegrityError as e:
        db.rollback()
        raise PropertyError("A record with those unique values already exists", 409) from e

def get(db, model, ident):
    obj = db.get(model, ident)
    if obj is None: raise PropertyError(f"{model.__name__} not found", 404)
    return obj

def update(db, model, ident, values):
    obj = get(db, model, ident)
    if model is Building and "total_floors" in values and values["total_floors"] is not None:
        highest = db.scalar(select(func.max(Floor.floor_number)).where(Floor.building_id == ident))
        if highest is not None and highest >= values["total_floors"]:
            raise PropertyError("Total floors cannot exclude an existing floor")
    if model is Floor and "floor_number" in values and values["floor_number"] is not None:
        building = get(db, Building, obj.building_id)
        if values["floor_number"] >= building.total_floors:
            raise PropertyError("Floor number must be below the building total floors")
    if model is Room:
        if values.get("room_type") is not None and values["room_type"] not in ("Single", "Double", "Triple", "Shared"):
            raise PropertyError("Invalid room type")
        if values.get("gender_policy") is not None and values["gender_policy"] not in ("Male", "Female", "Mixed", "Unrestricted"):
            raise PropertyError("Invalid gender policy")
        if values.get("status") is not None and values["status"] not in ("Available", "Occupied", "Under Maintenance", "Reserved"):
            raise PropertyError("Invalid room status")
    if model is Room and "capacity" in values:
        count = db.scalar(select(func.count(Bed.id)).where(Bed.room_id == ident))
        if values["capacity"] < count: raise PropertyError("Capacity cannot be lower than the existing bed count")
    for key, value in values.items():
        if value is not None: setattr(obj, key, value)
    return save(db, obj)

def delete(db, model, ident):
    obj = get(db, model, ident)
    try: db.delete(obj); db.commit()
    except IntegrityError as e:
        db.rollback(); raise PropertyError("Record cannot be deleted while dependent records exist", 409) from e

def add_floor(db, data):
    building = get(db, Building, data["building_id"])
    if data["floor_number"] >= building.total_floors: raise PropertyError("Floor number must be below the building total floors")
    return save(db, Floor(**data))

def add_room(db, data):
    get(db, Floor, data["floor_id"])
    if data["capacity"] <= 0: raise PropertyError("Room capacity must be greater than zero")
    if data["room_type"] not in ("Single", "Double", "Triple", "Shared"): raise PropertyError("Invalid room type")
    if data["gender_policy"] not in ("Male", "Female", "Mixed", "Unrestricted"): raise PropertyError("Invalid gender policy")
    if data["status"] not in ("Available", "Occupied", "Under Maintenance", "Reserved"): raise PropertyError("Invalid room status")
    return save(db, Room(**data))

def add_bed(db, data):
    room = get(db, Room, data["room_id"])
    count = db.scalar(select(func.count(Bed.id)).where(Bed.room_id == room.id))
    if count >= room.capacity: raise PropertyError("Bed count cannot exceed room capacity")
    return save(db, Bed(**data))
