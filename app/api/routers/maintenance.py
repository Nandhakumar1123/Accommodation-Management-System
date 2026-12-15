from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user, require_roles
from app.database.session import get_db
from app.models.resident import ResidentProfile
from app.models.user import User, UserRole
from app.schemas.maintenance import (
    MaintenanceAssign,
    MaintenanceCreate,
    MaintenanceOut,
    MaintenancePage,
    MaintenanceStatusUpdate,
    MaintenanceUpdate,
)
from app.services import maintenance as service
from app.services.billing import assigned_building_ids

router = APIRouter(prefix="/maintenance", tags=["maintenance"])
operators = require_roles(UserRole.ADMIN, UserRole.ACCOMMODATION_MANAGER)


def run(operation, *args):
    try:
        return operation(*args)
    except service.MaintenanceError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from error


def _profile_id(db: Session, user: User) -> int | None:
    return db.scalar(select(ResidentProfile.id).where(ResidentProfile.user_id == user.id))


def _check_building(db: Session, user: User, building_id: int) -> None:
    if user.role == UserRole.ACCOMMODATION_MANAGER and building_id not in (assigned_building_ids(db, user) or []):
        raise HTTPException(status_code=404, detail="Maintenance request not found")


def _check_request(db: Session, user: User, request_id: int) -> dict:
    item = run(service.get_request, db, request_id)
    _check_building(db, user, item["building_id"])
    return item


@router.post("", response_model=MaintenanceOut, status_code=201)
def create_request(
    data: MaintenanceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    if current_user.role == UserRole.ACCOMMODATION_MANAGER:
        _check_building(db, current_user, data.building_id)
    return run(service.create_request, db, data.model_dump(), current_user)


@router.get("/my-requests", response_model=MaintenancePage)
def my_requests(
    category: Literal["Electrical", "Plumbing", "Cleaning", "Furniture", "Internet", "Other"] | None = None,
    priority: Literal["Low", "Medium", "High", "Urgent"] | None = None,
    status: Literal["Open", "Assigned", "In Progress", "Resolved", "Closed"] | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return service.list_requests(
        db,
        page=page,
        page_size=page_size,
        category=category,
        priority=priority,
        status=status,
        reporter_id=_profile_id(db, current_user) or -1,
    )


@router.get("/assignees")
def list_assignees(
    db: Session = Depends(get_db),
    _current_user: User = Depends(operators),
):
    users = db.scalars(
        select(User)
        .where(User.is_active.is_(True), User.role.in_([UserRole.ADMIN, UserRole.ACCOMMODATION_MANAGER]))
        .order_by(User.full_name)
    ).all()
    return [{"id": user.id, "full_name": user.full_name, "role": user.role.value} for user in users]


@router.get("", response_model=MaintenancePage)
def list_requests(
    category: Literal["Electrical", "Plumbing", "Cleaning", "Furniture", "Internet", "Other"] | None = None,
    priority: Literal["Low", "Medium", "High", "Urgent"] | None = None,
    status: Literal["Open", "Assigned", "In Progress", "Resolved", "Closed"] | None = None,
    building_id: int | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    reporter_id = _profile_id(db, current_user) if current_user.role == UserRole.RESIDENT else None
    scope = assigned_building_ids(db, current_user) if current_user.role == UserRole.ACCOMMODATION_MANAGER else None
    if current_user.role == UserRole.ACCOMMODATION_MANAGER and building_id is not None and building_id not in (scope or []):
        raise HTTPException(status_code=404, detail="Building not found")
    return service.list_requests(
        db,
        page=page,
        page_size=page_size,
        category=category,
        priority=priority,
        status=status,
        building_id=building_id,
        reporter_id=reporter_id if reporter_id is not None else (-1 if current_user.role == UserRole.RESIDENT else None),
        allowed_building_ids=scope,
    )


@router.get("/{request_id}", response_model=MaintenanceOut)
def get_request(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    request = _check_request(db, current_user, request_id)
    if current_user.role == UserRole.RESIDENT:
        reporter_id = _profile_id(db, current_user)
        if reporter_id is None or request["reported_by"] != reporter_id:
            raise HTTPException(status_code=404, detail="Maintenance request not found")
    return request


@router.patch("/{request_id}", response_model=MaintenanceOut)
def patch_request(
    request_id: int,
    data: MaintenanceUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    _check_request(db, current_user, request_id)
    return run(service.update_request, db, request_id, data.model_dump(exclude_unset=True), current_user)


@router.patch("/{request_id}/assign", response_model=MaintenanceOut)
def assign_request(
    request_id: int,
    data: MaintenanceAssign,
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    _check_request(db, current_user, request_id)
    return run(service.assign_request, db, request_id, data.assigned_to, current_user, data.notes)


@router.patch("/{request_id}/status", response_model=MaintenanceOut)
def patch_status(
    request_id: int,
    data: MaintenanceStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    _check_request(db, current_user, request_id)
    return run(service.update_status, db, request_id, data.status, data.resolution_notes, current_user)
