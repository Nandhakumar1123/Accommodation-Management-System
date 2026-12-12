from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user, require_roles
from app.database.session import get_db
from app.models.user import User, UserRole
from app.schemas.resident import ResidentCreate, ResidentOut, ResidentPage, ResidentStatusUpdate, ResidentUpdate
from app.services import residents as service

router = APIRouter(prefix="/residents", tags=["residents"])
managers = require_roles(UserRole.ADMIN, UserRole.ACCOMMODATION_MANAGER)


def run(operation, *args):
    try:
        return operation(*args)
    except service.ResidentError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from error


def resident_page(
    db: Session,
    *,
    page: int,
    page_size: int,
    search: str | None,
    department: str | None,
    status: str | None,
    sort_by: str,
    sort_order: str,
    current_user: User,
):
    return service.list_residents(
        db,
        page=page,
        page_size=page_size,
        search=search,
        department=department,
        status=status,
        sort_by=sort_by,
        sort_order=sort_order,
        own_user_id=current_user.id if current_user.role == UserRole.RESIDENT else None,
    )


@router.post("", response_model=ResidentOut, status_code=201)
def create_resident(
    data: ResidentCreate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(managers),
):
    return run(service.create_resident, db, data.model_dump())


@router.get("/search", response_model=ResidentPage)
def search_residents(
    q: str | None = None,
    department: str | None = None,
    status: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    sort_by: str = Query("employee_id", pattern="^(employee_id|name|department|date_of_joining|status)$"),
    sort_order: str = Query("asc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db),
    _current_user: User = Depends(managers),
):
    return service.list_residents(db, page=page, page_size=page_size, search=q, department=department,
                                  status=status, sort_by=sort_by, sort_order=sort_order)


@router.get("", response_model=ResidentPage)
def list_residents(
    q: str | None = None,
    department: str | None = None,
    status: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    sort_by: str = Query("employee_id", pattern="^(employee_id|name|department|date_of_joining|status)$"),
    sort_order: str = Query("asc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return resident_page(db, page=page, page_size=page_size, search=q, department=department,
                         status=status, sort_by=sort_by, sort_order=sort_order, current_user=current_user)


@router.get("/{resident_id}", response_model=ResidentOut)
def get_resident(
    resident_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    profile = run(service.get_resident, db, resident_id)
    if current_user.role == UserRole.RESIDENT and profile.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Resident profile not found")
    return profile


@router.put("/{resident_id}", response_model=ResidentOut)
def put_resident(
    resident_id: int,
    data: ResidentUpdate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(managers),
):
    return run(service.update_resident, db, resident_id, data.model_dump())


@router.patch("/{resident_id}/status", response_model=ResidentOut)
def patch_resident_status(
    resident_id: int,
    data: ResidentStatusUpdate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(managers),
):
    return run(service.update_status, db, resident_id, data.status)
