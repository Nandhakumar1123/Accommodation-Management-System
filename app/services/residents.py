from math import ceil

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.resident import ResidentProfile
from app.models.user import User, UserRole
from app.models.allocation import Allocation
from app.models.property import Bed, Floor, Room
from app.models.billing import BuildingBillingAssignment
from app.models.resident_onboarding import ResidentOnboardingAssignment
from app.models.property import Building
from app.services.billing import assigned_building_ids


class ResidentError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code


def _commit(db: Session, profile: ResidentProfile, actor_id: int | None = None, action: str = "updated", changes: dict | None = None) -> ResidentProfile:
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


def create_resident(db: Session, values: dict, actor: User) -> ResidentProfile:
    user = db.get(User, values["user_id"])
    if user is None:
        raise ResidentError("User not found", 404)
    if user.role != UserRole.RESIDENT:
        raise ResidentError("Resident profiles can only be linked to Resident accounts", 422)
    if not user.is_active:
        raise ResidentError("Only active Resident accounts can be onboarded", 409)
    if db.scalar(select(ResidentProfile.id).where(ResidentProfile.user_id == user.id)) is not None:
        raise ResidentError("A resident profile already exists for that user or employee ID", 409)
    building_id = values.pop("building_id", None)
    assignment = db.scalar(select(ResidentOnboardingAssignment).where(ResidentOnboardingAssignment.user_id == user.id))
    if actor.role == UserRole.ACCOMMODATION_MANAGER:
        allowed = assigned_building_ids(db, actor) or []
        if building_id is None or building_id not in allowed:
            raise ResidentError("Building is not assigned to this Accommodation Manager", 404)
        if assignment is None or assignment.building_id != building_id:
            raise ResidentError("Resident account is not assigned to this building", 404)
    elif building_id is not None:
        if db.get(Building, building_id) is None:
            raise ResidentError("Building not found", 404)
        if assignment is None:
            assignment = ResidentOnboardingAssignment(user_id=user.id, building_id=building_id, assigned_by=actor.id)
            db.add(assignment)
        elif assignment.building_id != building_id:
            assignment.building_id = building_id
            assignment.assigned_by = actor.id

    profile = ResidentProfile(**{key: value for key, value in values.items() if key not in {"user_id", "building_id"}}, user_id=user.id)
    profile.user = user
    try:
        db.add(profile)
        db.commit()
        db.refresh(profile)
        return profile
    except IntegrityError as error:
        db.rollback()
        raise ResidentError("A resident profile already exists for that user or employee ID", 409) from error


def list_eligible_resident_users(db: Session, *, building_id: int | None = None) -> list[User]:
    query = select(User)
    if building_id is not None:
        query = query.join(ResidentOnboardingAssignment, ResidentOnboardingAssignment.user_id == User.id).where(
            ResidentOnboardingAssignment.building_id == building_id
        )
    return db.scalars(
        query
        .outerjoin(ResidentProfile, ResidentProfile.user_id == User.id)
        .where(
            User.role == UserRole.RESIDENT,
            User.is_active.is_(True),
            ResidentProfile.id.is_(None),
        )
        .order_by(User.full_name, User.id)
    ).all()


def assign_eligible_user_to_building(db: Session, *, user_id: int, building_id: int, actor: User) -> ResidentOnboardingAssignment:
    if actor.role != UserRole.ADMIN:
        raise ResidentError("Only Admins may assign onboarding buildings", 403)
    user = db.get(User, user_id)
    if user is None or user.role != UserRole.RESIDENT or not user.is_active:
        raise ResidentError("Eligible Resident account not found", 404)
    if db.scalar(select(ResidentProfile.id).where(ResidentProfile.user_id == user_id)) is not None:
        raise ResidentError("Resident profile already exists", 409)
    if db.get(Building, building_id) is None:
        raise ResidentError("Building not found", 404)
    existing = db.scalar(select(ResidentOnboardingAssignment).where(ResidentOnboardingAssignment.user_id == user_id))
    if existing is not None:
        raise ResidentError("Resident account already has an onboarding building assignment", 409)
    assignment = ResidentOnboardingAssignment(user_id=user_id, building_id=building_id, assigned_by=actor.id)
    db.add(assignment)
    try:
        db.commit()
        db.refresh(assignment)
        return assignment
    except IntegrityError as error:
        db.rollback()
        raise ResidentError("Resident onboarding assignment already exists", 409) from error


def update_resident(db: Session, resident_id: int, values: dict, actor_id: int | None = None) -> ResidentProfile:
    profile = get_resident(db, resident_id)
    for key, value in values.items():
        setattr(profile, key, value)
    return _commit(db, profile, actor_id)


def update_status(db: Session, resident_id: int, status_value: str, actor_id: int | None = None) -> ResidentProfile:
    profile = get_resident(db, resident_id)
    profile.status = status_value
    return _commit(db, profile, actor_id)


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
    allowed_building_ids: list[int] | None = None,
):
    filters = []
    if own_user_id is not None:
        filters.append(ResidentProfile.user_id == own_user_id)
    if allowed_building_ids is not None:
        allocation_scope = (
            select(Allocation.id)
            .join(Bed, Bed.id == Allocation.bed_id)
            .join(Room, Room.id == Bed.room_id)
            .join(Floor, Floor.id == Room.floor_id)
            .where(
                Allocation.resident_id == ResidentProfile.id,
                Floor.building_id.in_(allowed_building_ids),
            )
            .exists()
        )
        onboarding_scope = select(ResidentOnboardingAssignment.id).where(
            ResidentOnboardingAssignment.user_id == ResidentProfile.user_id,
            ResidentOnboardingAssignment.building_id.in_(allowed_building_ids),
        ).exists()
        filters.append(or_(allocation_scope, onboarding_scope))
    if search:
        term = f"%{search.strip()}%"
        filters.append(or_(
            ResidentProfile.employee_id.ilike(term),
            ResidentProfile.department.ilike(term),
            User.full_name.ilike(term),
        ))
    if department and department.strip():
        filters.append(ResidentProfile.department.ilike(f"%{department.strip()}%"))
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
