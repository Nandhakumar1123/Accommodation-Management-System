from math import ceil

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.user import User, UserRole


class UserManagementError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code


def list_users(db: Session, *, page: int, page_size: int, search: str | None = None,
               role: UserRole | None = None, is_active: bool | None = None) -> dict:
    query = select(User)
    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.where(or_(User.full_name.ilike(term), User.email.ilike(term), User.mobile_number.ilike(term)))
    if role is not None:
        query = query.where(User.role == role)
    if is_active is not None:
        query = query.where(User.is_active.is_(is_active))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(User.full_name, User.id).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": items, "total": total, "page": page, "page_size": page_size,
            "pages": ceil(total / page_size) if total else 0}


def create_user(db: Session, *, values: dict, actor: User) -> User:
    if values["role"] == UserRole.ADMIN:
        raise UserManagementError("Admin accounts cannot be created through User Management", 422)
    user = User(
        full_name=values["full_name"], email=str(values["email"]).lower(),
        mobile_number=values["mobile_number"], hashed_password=hash_password(values["password"]),
        role=values["role"], is_active=True,
    )
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError as error:
        db.rollback()
        raise UserManagementError("An account with this email already exists", 409) from error


def set_user_active(db: Session, *, user_id: int, is_active: bool, actor: User) -> User:
    target = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if target is None:
        raise UserManagementError("User not found", 404)
    if not is_active and target.id == actor.id:
        raise UserManagementError("You cannot deactivate your own account", 409)
    if not is_active and target.role == UserRole.ADMIN and target.is_active:
        active_admin_count = db.scalar(select(func.count()).select_from(User).where(User.role == UserRole.ADMIN, User.is_active.is_(True))) or 0
        if active_admin_count <= 1:
            raise UserManagementError("The last active Admin account cannot be deactivated", 409)
    target.is_active = is_active
    try:
        db.commit()
        db.refresh(target)
        return target
    except IntegrityError as error:
        db.rollback()
        raise UserManagementError("Could not update user account status", 409) from error
