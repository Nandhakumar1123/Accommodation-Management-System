from math import ceil

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.resident import ResidentProfile
from app.models.user import User, UserRole


class ResidentError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code


def _commit(db: Session, profile: ResidentProfile) -> ResidentProfile:
    try:
        db.add(profile)
        db.commit()
        db.refresh(profile)
        return profile
    except IntegrityError as error:
        db.rollback()
        raise ResidentError("A resident profile already exists for that user or employee ID", 409) from error


def get_resident(db: Session, resident_id: int) -> ResidentProfile:
    profile = db.scalar(
        select(ResidentProfile)
        .options(selectinload(ResidentProfile.user))
        .where(ResidentProfile.id == resident_id)
    )
    if profile is None:
        raise ResidentError("Resident profile not found", 404)
    return profile


def create_resident(db: Session, values: dict) -> ResidentProfile:
    user = db.get(User, values["user_id"])
    if user is None:
        raise ResidentError("User not found", 404)
    if user.role != UserRole.RESIDENT:
        raise ResidentError("Resident profiles can only be linked to Resident accounts", 422)
    profile = ResidentProfile(**values)
    profile.user = user
    return _commit(db, profile)


def update_resident(db: Session, resident_id: int, values: dict) -> ResidentProfile:
    profile = get_resident(db, resident_id)
    for key, value in values.items():
        setattr(profile, key, value)
    return _commit(db, profile)


def update_status(db: Session, resident_id: int, status_value: str) -> ResidentProfile:
    profile = get_resident(db, resident_id)
    profile.status = status_value
    return _commit(db, profile)


def list_residents(
    db: Session,
    *,
    page: int,
    page_size: int,
    search: str | None = None,
    department: str | None = None,
    status: str | None = None,
    sort_by: str = "employee_id",
    sort_order: str = "asc",
    own_user_id: int | None = None,
):
    filters = []
    if own_user_id is not None:
        filters.append(ResidentProfile.user_id == own_user_id)
    if search:
        term = f"%{search.strip()}%"
        filters.append(or_(
            ResidentProfile.employee_id.ilike(term),
            ResidentProfile.department.ilike(term),
            User.full_name.ilike(term),
        ))
    if department:
        filters.append(ResidentProfile.department.ilike(department.strip()))
    if status:
        filters.append(ResidentProfile.status == status)

    base = select(ResidentProfile).join(User).where(*filters)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    sort_columns = {
        "employee_id": ResidentProfile.employee_id,
        "name": User.full_name,
        "department": ResidentProfile.department,
        "date_of_joining": ResidentProfile.date_of_joining,
        "status": ResidentProfile.status,
    }
    column = sort_columns[sort_by]
    column = column.desc() if sort_order == "desc" else column.asc()
    rows = db.scalars(
        base.options(selectinload(ResidentProfile.user))
        .order_by(column, ResidentProfile.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": ceil(total / page_size) if total else 0,
    }
