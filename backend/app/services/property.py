from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.models.allocation import Allocation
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

def _validate_capacity(capacity):
    if not isinstance(capacity, int) or isinstance(capacity, bool) or not 2 <= capacity <= 4:
        raise PropertyError("Room capacity must be between 2 and 4 beds")

def _validate_bed_number(bed_number):
    if not isinstance(bed_number, str):
        raise PropertyError("Bed number must be text")
    value = bed_number.strip()
    if not value:
        raise PropertyError("Bed number cannot be blank")
    if len(value) > 40:
        raise PropertyError("Bed number cannot exceed 40 characters")
    return value

def update(db, model, ident, values):
    if model is Room:
        obj = db.scalar(select(Room).where(Room.id == ident).with_for_update())
        if obj is None: raise PropertyError(f"{model.__name__} not found", 404)
    else:
        obj = get(db, model, ident)
    if model is Building and "total_floors" in values and values["total_floors"] is not None:
        highest = db.scalar(select(func.max(Floor.floor_number)).where(Floor.building_id == ident))
        if highest is not None and highest >= values["total_floors"]:
            raise PropertyError("Total floors cannot exclude an existing floor")
    if model is Floor and "floor_number" in values and values["floor_number"] is not None:
        building = get(db, Building, obj.building_id)
        if values["floor_number"] >= building.total_floors:
            raise PropertyError(
                f"Floor number must be between 0 and {building.total_floors - 1} for this building",
                422,
            )
    if model is Room:
        if values.get("room_type") is not None and values["room_type"] not in ("Single", "Double", "Triple", "Shared"):
            raise PropertyError("Invalid room type")
        if values.get("gender_policy") is not None and values["gender_policy"] not in ("Male", "Female", "Mixed", "Unrestricted"):
            raise PropertyError("Invalid gender policy")
        if values.get("status") is not None and values["status"] not in ("Available", "Occupied", "Under Maintenance", "Reserved"):
            raise PropertyError("Invalid room status")
    if model is Room and "capacity" in values:
        if values["capacity"] is not None:
            _validate_capacity(values["capacity"])
        count = db.scalar(select(func.count(Bed.id)).where(Bed.room_id == ident))
        if values["capacity"] is not None and values["capacity"] < count:
            raise PropertyError("Capacity cannot be lower than the current registered-bed count")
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
    if data["floor_number"] >= building.total_floors:
        raise PropertyError(
            f"Floor number must be between 0 and {building.total_floors - 1} for this building",
            422,
        )
    return save(db, Floor(**data))

def add_room(db, data):
    values = dict(data)
    bed_numbers = values.pop("bed_numbers", None)
    _validate_capacity(values.get("capacity"))
    if not isinstance(bed_numbers, (list, tuple)) or len(bed_numbers) < 2:
        raise PropertyError("A room must be created with at least two registered beds")
    if len(bed_numbers) > 4:
        raise PropertyError("A room cannot have more than four registered beds")
    normalized_bed_numbers = [_validate_bed_number(number) for number in bed_numbers]
    if len(set(normalized_bed_numbers)) != len(normalized_bed_numbers):
        raise PropertyError("Initial bed numbers must be unique")
    if len(normalized_bed_numbers) > values["capacity"]:
        raise PropertyError("Initial bed count cannot exceed room capacity")
    get(db, Floor, values["floor_id"])
    if values["room_type"] not in ("Single", "Double", "Triple", "Shared"): raise PropertyError("Invalid room type")
    if values["gender_policy"] not in ("Male", "Female", "Mixed", "Unrestricted"): raise PropertyError("Invalid gender policy")
    if values["status"] not in ("Available", "Occupied", "Under Maintenance", "Reserved"): raise PropertyError("Invalid room status")
    room = Room(
        **values,
        beds=[Bed(bed_number=number, status="Available") for number in normalized_bed_numbers],
    )
    try:
        db.add(room)
        db.commit()
        db.refresh(room)
        return room
    except IntegrityError as e:
        db.rollback()
        raise PropertyError("Room number or an initial bed number already exists", 409) from e
    except Exception:
        db.rollback()
        raise

def add_bed(db, data):
    room = db.scalar(select(Room).where(Room.id == data["room_id"]).with_for_update())
    if room is None: raise PropertyError("Room not found", 404)
    _validate_capacity(room.capacity)
    count = db.scalar(select(func.count(Bed.id)).where(Bed.room_id == room.id))
    if count >= room.capacity or count >= 4:
        raise PropertyError("Room already has its maximum registered-bed capacity")
    values = dict(data)
    values["bed_number"] = _validate_bed_number(values.get("bed_number"))
    duplicate = db.scalar(
        select(Bed.id).where(Bed.room_id == room.id, Bed.bed_number == values["bed_number"]).limit(1)
    )
    if duplicate is not None:
        raise PropertyError("A bed with this number already exists in the room", 409)
    return save(db, Bed(**values))

def delete_bed(db, ident):
    bed = get(db, Bed, ident)
    room = db.scalar(select(Room).where(Room.id == bed.room_id).with_for_update())
    if room is None: raise PropertyError("Room not found", 404)
    if bed.status == "Occupied":
        raise PropertyError("Occupied beds cannot be deleted")
    active_allocation = db.scalar(
        select(Allocation.id)
        .where(Allocation.bed_id == ident, Allocation.status == "Active")
        .limit(1)
    )
    if active_allocation is not None:
        raise PropertyError("A bed assigned to an active allocation cannot be deleted")
    allocation_reference = db.scalar(
        select(Allocation.id).where(Allocation.bed_id == ident).limit(1)
    )
    if allocation_reference is not None:
        raise PropertyError("A bed referenced by allocation history cannot be deleted")
    count = db.scalar(select(func.count(Bed.id)).where(Bed.room_id == room.id))
    if count <= 2:
        raise PropertyError("A room must retain at least two registered beds")
    return delete(db, Bed, ident)
