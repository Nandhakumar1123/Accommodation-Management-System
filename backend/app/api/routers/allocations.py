from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user, require_roles
from app.database.session import get_db
from app.models.resident import ResidentProfile
from app.models.user import User, UserRole
from app.schemas.allocation import (
    AllocationCreate,
    AllocationOut,
    AllocationPage,
    AllocationUpdate,
    AvailableBedOut,
    CheckoutRequest,
    TransferRequest,
)
from app.services import allocations as service

router = APIRouter(prefix="/allocations", tags=["allocations"])
operators = require_roles(UserRole.ADMIN, UserRole.ACCOMMODATION_MANAGER)


def run(operation, *args):
    try:
        return operation(*args)
    except service.AllocationError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from error


def _check_date_range(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_to < date_from:
        raise HTTPException(status_code=422, detail="date_to cannot be earlier than date_from")


def _resident_profile_id(db: Session, user: User) -> int | None:
    return db.scalar(select(ResidentProfile.id).where(ResidentProfile.user_id == user.id))


@router.post("", response_model=AllocationOut, status_code=201)
def create_allocation(
    data: AllocationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    return run(service.create_allocation, db, data.model_dump(), current_user.id)


@router.get("/available-beds", response_model=list[AvailableBedOut])
def get_available_beds(
    resident_id: int | None = None,
    building_id: int | None = None,
    floor_id: int | None = None,
    room_id: int | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
    _current_user: User = Depends(operators),
):
    return service.available_beds(
        db,
        resident_id=resident_id,
        building_id=building_id,
        floor_id=floor_id,
        room_id=room_id,
        search=search,
    )


@router.get("/resident/{resident_id}", response_model=list[AllocationOut])
def get_resident_history(
    resident_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    profile = db.get(ResidentProfile, resident_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Resident profile not found")
    if current_user.role == UserRole.RESIDENT and profile.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Resident profile not found")
    return service.resident_history(db, resident_id)


@router.get("", response_model=AllocationPage)
def list_allocations(
    building_id: int | None = None,
    floor_id: int | None = None,
    room_id: int | None = None,
    resident_id: int | None = None,
    status: Literal["Active", "Completed", "Cancelled"] | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    _check_date_range(date_from, date_to)
    own_resident_id = None
    if current_user.role == UserRole.RESIDENT:
        own_resident_id = _resident_profile_id(db, current_user) or -1
        if resident_id is not None and resident_id != own_resident_id:
            raise HTTPException(status_code=404, detail="Resident profile not found")
    return service.list_allocations(
        db,
        page=page,
        page_size=page_size,
        building_id=building_id,
        floor_id=floor_id,
        room_id=room_id,
        resident_id=resident_id,
        status=status,
        date_from=date_from,
        date_to=date_to,
        own_resident_id=own_resident_id,
    )


@router.get("/{allocation_id}", response_model=AllocationOut)
def get_allocation(
    allocation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    allocation = run(service.get_allocation, db, allocation_id)
    if current_user.role == UserRole.RESIDENT:
        profile_id = _resident_profile_id(db, current_user)
        if profile_id is None or allocation["resident_id"] != profile_id:
            raise HTTPException(status_code=404, detail="Allocation not found")
    return allocation


@router.put("/{allocation_id}", response_model=AllocationOut)
def put_allocation(
    allocation_id: int,
    data: AllocationUpdate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(operators),
):
    return run(service.update_allocation, db, allocation_id, data.model_dump(exclude_unset=True))


@router.post("/{allocation_id}/checkout", response_model=AllocationOut)
def checkout(
    allocation_id: int,
    data: CheckoutRequest,
    db: Session = Depends(get_db),
    _current_user: User = Depends(operators),
):
    return run(service.checkout_allocation, db, allocation_id, data.actual_check_out_date, data.allocation_notes)


@router.post("/{allocation_id}/transfer", response_model=AllocationOut, status_code=201)
def transfer(
    allocation_id: int,
    data: TransferRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    return run(service.transfer_allocation, db, allocation_id, data.model_dump(), current_user.id)
