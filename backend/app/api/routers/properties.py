from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.dependencies import get_current_active_user, require_roles
from app.database.session import get_db
from app.models.user import User, UserRole
from app.models.property import Building, Floor, Room, Bed
from app.models.allocation import Allocation
from app.models.resident import ResidentProfile
from app.schemas.property import *
from app.services import property as service
from app.services.billing import assigned_building_ids

router = APIRouter(prefix="/properties", tags=["properties"])
writer = require_roles(UserRole.ADMIN, UserRole.ACCOMMODATION_MANAGER)
admin = require_roles(UserRole.ADMIN)

def require_building_access(db, user: User, building_id: int):
    if user.role == UserRole.ACCOMMODATION_MANAGER and building_id not in (assigned_building_ids(db, user) or []):
        raise HTTPException(status_code=404, detail="Property not found")

def entity_building_id(db, model, ident):
    if model is Building: return ident
    if model is Floor: return db.scalar(select(Floor.building_id).where(Floor.id == ident))
    if model is Room: return db.scalar(select(Floor.building_id).join(Room, Room.floor_id == Floor.id).where(Room.id == ident))
    return db.scalar(select(Floor.building_id).join(Room, Room.floor_id == Floor.id).join(Bed, Bed.room_id == Room.id).where(Bed.id == ident))

def require_entity_access(db, user: User, model, ident):
    building_id = entity_building_id(db, model, ident)
    if building_id is None: raise HTTPException(status_code=404, detail="Property not found")
    require_building_access(db, user, building_id)
    if user.role == UserRole.RESIDENT:
        building_ids, floor_ids, room_ids, bed_ids = _resident_scope(db, user)
        entity_ids = {Building: building_ids, Floor: floor_ids, Room: room_ids, Bed: bed_ids}[model]
        if ident not in entity_ids:
            raise HTTPException(status_code=404, detail="Property not found")

def _resident_scope(db, user: User):
    rows = db.execute(
        select(Building.id, Floor.id, Room.id, Bed.id)
        .join(Floor, Floor.building_id == Building.id)
        .join(Room, Room.floor_id == Floor.id)
        .join(Bed, Bed.room_id == Room.id)
        .join(Allocation, Allocation.bed_id == Bed.id)
        .join(ResidentProfile, ResidentProfile.id == Allocation.resident_id)
        .where(ResidentProfile.user_id == user.id, Allocation.status == "Active")
    ).all()
    return tuple({row[i] for row in rows} for i in range(4))

def run(fn, *args):
    try: return fn(*args)
    except service.PropertyError as e: raise HTTPException(status_code=e.status_code, detail=e.message) from e

@router.get("/buildings", response_model=list[BuildingOut])
def buildings(search: str | None = None, status_filter: str | None = Query(None, alias="status"), db: Session = Depends(get_db), current_user: User=Depends(get_current_active_user)):
    q = select(Building)
    resident_scope = _resident_scope(db,current_user) if current_user.role == UserRole.RESIDENT else None
    if resident_scope is not None: q=q.where(Building.id.in_(resident_scope[0]))
    if current_user.role == UserRole.ACCOMMODATION_MANAGER: q=q.where(Building.id.in_(assigned_building_ids(db, current_user) or []))
    if search: q = q.where((Building.name.ilike(f"%{search}%")) | (Building.building_code.ilike(f"%{search}%")) | (Building.address.ilike(f"%{search}%")))
    if status_filter: q = q.where(Building.status == status_filter)
    return list(db.scalars(q.order_by(Building.name)))

@router.post("/buildings", response_model=BuildingOut, status_code=201)
def create_building(data: BuildingCreate, db: Session=Depends(get_db), _=Depends(admin)):
    return run(service.save, db, Building(**data.model_dump()))

@router.get("/buildings/{ident}", response_model=BuildingOut)
def building(ident: int, db: Session=Depends(get_db), current_user: User=Depends(get_current_active_user)):
    require_entity_access(db,current_user,Building,ident); return run(service.get, db, Building, ident)

@router.patch("/buildings/{ident}", response_model=BuildingOut)
def patch_building(ident: int, data: BuildingUpdate, db: Session=Depends(get_db), current_user: User=Depends(writer)):
    require_entity_access(db,current_user,Building,ident); return run(service.update, db, Building, ident, data.model_dump(exclude_unset=True))

@router.delete("/buildings/{ident}", status_code=204)
def remove_building(ident: int, db: Session=Depends(get_db), _=Depends(admin)): run(service.delete, db, Building, ident); return Response(status_code=204)

@router.get("/floors", response_model=list[FloorOut])
def floors(building_id: int | None=None, db: Session=Depends(get_db), current_user: User=Depends(get_current_active_user)):
    q=select(Floor)
    if current_user.role == UserRole.RESIDENT:
        building_ids, floor_ids, _, _ = _resident_scope(db,current_user); q=q.where(Floor.id.in_(floor_ids), Floor.building_id.in_(building_ids))
    if current_user.role == UserRole.ACCOMMODATION_MANAGER:
        scope=assigned_building_ids(db,current_user) or []; q=q.where(Floor.building_id.in_([building_id] if building_id in scope else scope) if building_id is None or building_id in scope else Floor.id == -1)
    if building_id is not None: q=q.where(Floor.building_id==building_id)
    return list(db.scalars(q.order_by(Floor.building_id, Floor.floor_number)))

@router.post("/floors", response_model=FloorOut, status_code=201)
def create_floor(data: FloorCreate, db: Session=Depends(get_db), current_user: User=Depends(writer)):
    require_building_access(db,current_user,data.building_id); return run(service.add_floor, db, data.model_dump())

@router.get("/floors/{ident}", response_model=FloorOut)
def floor(ident: int, db: Session=Depends(get_db), current_user: User=Depends(get_current_active_user)):
    require_entity_access(db,current_user,Floor,ident); return run(service.get, db, Floor, ident)

@router.patch("/floors/{ident}", response_model=FloorOut)
def patch_floor(ident: int, data: FloorUpdate, db: Session=Depends(get_db), current_user: User=Depends(writer)):
    require_entity_access(db,current_user,Floor,ident); return run(service.update, db, Floor, ident, data.model_dump(exclude_unset=True))

@router.delete("/floors/{ident}", status_code=204)
def remove_floor(ident: int, db: Session=Depends(get_db), _=Depends(admin)): run(service.delete, db, Floor, ident); return Response(status_code=204)

@router.get("/rooms", response_model=list[RoomOut])
def rooms(building_id: int | None=None, floor_id: int | None=None, room_type: str | None=None, status_filter: str | None=Query(None, alias="status"), search: str | None=None, db: Session=Depends(get_db), current_user: User=Depends(get_current_active_user)):
    q=select(Room).join(Floor)
    if current_user.role == UserRole.RESIDENT:
        building_ids, floor_ids, room_ids, _ = _resident_scope(db,current_user); q=q.where(Room.id.in_(room_ids), Floor.id.in_(floor_ids), Floor.building_id.in_(building_ids))
    if current_user.role == UserRole.ACCOMMODATION_MANAGER:
        scope=assigned_building_ids(db,current_user) or []; q=q.where(Floor.building_id.in_([building_id] if building_id in scope else scope) if building_id is None or building_id in scope else Room.id == -1)
    if building_id is not None: q=q.where(Floor.building_id==building_id)
    if floor_id is not None: q=q.where(Room.floor_id==floor_id)
    if room_type: q=q.where(Room.room_type==room_type)
    if status_filter: q=q.where(Room.status==status_filter)
    if search: q=q.where(Room.room_number.ilike(f"%{search}%"))
    return list(db.scalars(q.order_by(Floor.building_id, Room.floor_id, Room.room_number)))

@router.post("/rooms", response_model=RoomOut, status_code=201)
def create_room(data: RoomCreate, db: Session=Depends(get_db), current_user: User=Depends(writer)):
    require_entity_access(db,current_user,Floor,data.floor_id); return run(service.add_room, db, data.model_dump())

@router.get("/rooms/{ident}", response_model=RoomOut)
def room(ident: int, db: Session=Depends(get_db), current_user: User=Depends(get_current_active_user)):
    require_entity_access(db,current_user,Room,ident); return run(service.get, db, Room, ident)

@router.patch("/rooms/{ident}", response_model=RoomOut)
def patch_room(ident: int, data: RoomUpdate, db: Session=Depends(get_db), current_user: User=Depends(writer)):
    require_entity_access(db,current_user,Room,ident); return run(service.update, db, Room, ident, data.model_dump(exclude_unset=True))

@router.delete("/rooms/{ident}", status_code=204)
def remove_room(ident: int, db: Session=Depends(get_db), _=Depends(admin)): run(service.delete, db, Room, ident); return Response(status_code=204)

@router.get("/beds", response_model=list[BedOut])
def beds(room_id: int, db: Session=Depends(get_db), current_user: User=Depends(get_current_active_user)):
    resident_scope = _resident_scope(db,current_user) if current_user.role == UserRole.RESIDENT else None
    if resident_scope is not None and room_id not in resident_scope[2]:
        raise HTTPException(status_code=404, detail="Property not found")
    require_entity_access(db,current_user,Room,room_id)
    run(service.get, db, Room, room_id)
    query = select(Bed).where(Bed.room_id==room_id)
    if resident_scope is not None: query=query.where(Bed.id.in_(resident_scope[3]))
    return list(db.scalars(query.order_by(Bed.bed_number)))

@router.post("/beds", response_model=BedOut, status_code=201)
def create_bed(data: BedCreate, db: Session=Depends(get_db), current_user: User=Depends(writer)):
    require_entity_access(db,current_user,Room,data.room_id); return run(service.add_bed, db, data.model_dump())

@router.get("/beds/{ident}", response_model=BedOut)
def bed(ident: int, db: Session=Depends(get_db), current_user: User=Depends(get_current_active_user)):
    require_entity_access(db,current_user,Bed,ident); return run(service.get, db, Bed, ident)

@router.patch("/beds/{ident}", response_model=BedOut)
def patch_bed(ident: int, data: BedUpdate, db: Session=Depends(get_db), current_user: User=Depends(writer)):
    require_entity_access(db,current_user,Bed,ident); return run(service.update, db, Bed, ident, data.model_dump(exclude_unset=True))

@router.delete("/beds/{ident}", status_code=204)
def remove_bed(ident: int, db: Session=Depends(get_db), _=Depends(admin)): run(service.delete, db, Bed, ident); return Response(status_code=204)

@router.get("/hierarchy")
def hierarchy(db: Session=Depends(get_db), current_user: User=Depends(get_current_active_user)):
    q=select(Building).order_by(Building.name)
    resident_scope = _resident_scope(db,current_user) if current_user.role == UserRole.RESIDENT else None
    if resident_scope is not None: q=q.where(Building.id.in_(resident_scope[0]))
    if current_user.role == UserRole.ACCOMMODATION_MANAGER: q=q.where(Building.id.in_(assigned_building_ids(db,current_user) or []))
    buildings = db.scalars(q).all()
    return [{"building": BuildingOut.model_validate(b), "floors": [
        {"floor": FloorOut.model_validate(f), "rooms": [
            {"room": RoomOut.model_validate(r), "beds": [BedOut.model_validate(bed) for bed in r.beds
                                                             if resident_scope is None or bed.id in resident_scope[3]]}
             for r in f.rooms if resident_scope is None or r.id in resident_scope[2]]}
        for f in b.floors if resident_scope is None or f.id in resident_scope[1]]}
        for b in buildings]
