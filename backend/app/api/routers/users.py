from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.database.session import get_db
from app.models.user import User, UserRole
from app.schemas.users import AdminUserCreate, AdminUserOut, AdminUserPage, UserActiveUpdate
from app.services import users as service

router = APIRouter(prefix="/users", tags=["user management"])
admin_only = require_roles(UserRole.ADMIN)


def run(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except service.UserManagementError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from error


@router.get("", response_model=AdminUserPage)
def get_users(
    q: str | None = Query(default=None, max_length=200),
    role: UserRole | None = None,
    is_active: bool | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = Depends(get_db),
    _actor: User = Depends(admin_only),
):
    return service.list_users(db, page=page, page_size=page_size, search=q, role=role, is_active=is_active)


@router.post("", response_model=AdminUserOut, status_code=201)
def post_user(
    data: AdminUserCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(admin_only),
):
    return run(service.create_user, db, values=data.model_dump(), actor=actor)


@router.patch("/{user_id}/active", response_model=AdminUserOut)
def patch_user_active(
    user_id: int,
    data: UserActiveUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(admin_only),
):
    return run(service.set_user_active, db, user_id=user_id, is_active=data.is_active, actor=actor)
