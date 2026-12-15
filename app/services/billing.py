import calendar
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import ceil

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.allocation import Allocation
from app.models.billing import (
    BuildingBillingAssignment,
    Payment,
    PaymentAllocation,
    RentConfiguration,
    ResidentCharge,
)
from app.models.property import Bed, Building, Floor, Room
from app.models.resident import ResidentProfile
from app.models.resident_onboarding import ResidentOnboardingAssignment
from app.models.user import User, UserRole

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


class BillingError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code


def assigned_building_ids(db: Session, user: User) -> list[int] | None:
    if user.role in (UserRole.ADMIN, UserRole.RESIDENT):
        return None
    return list(
        db.scalars(
            select(BuildingBillingAssignment.building_id)
            .where(BuildingBillingAssignment.manager_id == user.id)
            .order_by(BuildingBillingAssignment.building_id)
        ).all()
    )


def ensure_building_access(db: Session, user: User, building_id: int) -> None:
    if user.role == UserRole.ADMIN:
        return
    if building_id not in (assigned_building_ids(db, user) or []):
        raise BillingError("Building is not assigned to this Accommodation Manager", 404)


def charge_building_id(db: Session, charge_id: int) -> int | None:
    return db.scalar(
        select(Floor.building_id)
        .join(Room, Room.floor_id == Floor.id)
        .join(Bed, Bed.room_id == Room.id)
        .join(Allocation, Allocation.bed_id == Bed.id)
        .join(ResidentCharge, ResidentCharge.allocation_id == Allocation.id)
        .where(ResidentCharge.id == charge_id)
    )


def resident_has_building(db: Session, resident_id: int, building_ids: list[int]) -> bool:
    if not building_ids:
        return False
    has_allocation = db.scalar(
        select(Allocation.id)
        .join(Bed, Allocation.bed_id == Bed.id)
        .join(Room, Bed.room_id == Room.id)
        .join(Floor, Room.floor_id == Floor.id)
        .where(Allocation.resident_id == resident_id, Floor.building_id.in_(building_ids))
        .limit(1)
    ) is not None
    if has_allocation:
        return True
    return db.scalar(
        select(ResidentOnboardingAssignment.id)
        .join(ResidentProfile, ResidentProfile.user_id == ResidentOnboardingAssignment.user_id)
        .where(ResidentProfile.id == resident_id, ResidentOnboardingAssignment.building_id.in_(building_ids))
        .limit(1)
    ) is not None


def list_billing_buildings(db: Session, user: User) -> list[dict]:
    query = select(Building)
    building_ids = assigned_building_ids(db, user)
    if building_ids is not None:
        query = query.where(Building.id.in_(building_ids))
    return [
        {"id": building.id, "name": building.name}
        for building in db.scalars(query.order_by(Building.name, Building.id)).all()
    ]


def list_billing_residents(db: Session, user: User) -> list[dict]:
    query = (
        select(ResidentProfile)
        .join(User, ResidentProfile.user_id == User.id)
        .join(Allocation, Allocation.resident_id == ResidentProfile.id)
        .join(Bed, Allocation.bed_id == Bed.id)
        .join(Room, Bed.room_id == Room.id)
        .join(Floor, Room.floor_id == Floor.id)
        .distinct()
    )
    building_ids = assigned_building_ids(db, user)
    if building_ids is not None:
        query = query.where(Floor.building_id.in_(building_ids))
    profiles = db.scalars(
        query.options(joinedload(ResidentProfile.user))
        .order_by(ResidentProfile.employee_id, ResidentProfile.id)
    ).unique().all()
    return [
        {
            "id": profile.id,
            "employee_id": profile.employee_id,
            "user": {"full_name": profile.user.full_name},
        }
        for profile in profiles
    ]


def assign_manager_to_building(db: Session, manager_id: int, building_id: int, actor: User) -> dict:
    manager = db.get(User, manager_id)
    if manager is None or manager.role != UserRole.ACCOMMODATION_MANAGER or not manager.is_active:
        raise BillingError("Active Accommodation Manager not found", 404)
    building = db.get(Building, building_id)
    if building is None:
        raise BillingError("Building not found", 404)
    item = BuildingBillingAssignment(
        manager_id=manager.id,
        building_id=building.id,
        assigned_by=actor.id,
    )
    db.add(item)
    _commit(db, "This Accommodation Manager is already assigned to the building")
    return get_manager_building_assignment(db, item.id)


def list_managers(db: Session) -> list[dict]:
    managers = db.scalars(
        select(User)
        .where(User.role == UserRole.ACCOMMODATION_MANAGER, User.is_active.is_(True))
        .order_by(User.full_name, User.id)
    ).all()
    return [{"id": user.id, "full_name": user.full_name, "email": user.email} for user in managers]


def list_manager_building_assignments(db: Session) -> list[dict]:
    items = db.scalars(
        select(BuildingBillingAssignment)
        .options(
            joinedload(BuildingBillingAssignment.manager),
            joinedload(BuildingBillingAssignment.building),
        )
        .order_by(BuildingBillingAssignment.manager_id, BuildingBillingAssignment.building_id)
    ).all()
    return [_manager_assignment_out(item) for item in items]


def _manager_assignment_out(item: BuildingBillingAssignment) -> dict:
    return {
        "id": item.id,
        "manager_id": item.manager_id,
        "manager_name": item.manager.full_name,
        "manager_email": item.manager.email,
        "building_id": item.building_id,
        "building_name": item.building.name,
        "assigned_by": item.assigned_by,
        "created_at": item.created_at,
    }


def get_manager_building_assignment(db: Session, assignment_id: int) -> dict:
    item = db.scalar(
        select(BuildingBillingAssignment)
        .options(
            joinedload(BuildingBillingAssignment.manager),
            joinedload(BuildingBillingAssignment.building),
        )
        .where(BuildingBillingAssignment.id == assignment_id)
    )
    if item is None:
        raise BillingError("Building assignment not found", 404)
    return _manager_assignment_out(item)


def remove_manager_building_assignment(db: Session, assignment_id: int) -> None:
    item = db.get(BuildingBillingAssignment, assignment_id)
    if item is None:
        raise BillingError("Building assignment not found", 404)
    db.delete(item)
    _commit(db)


def _commit(db: Session, message: str = "Billing record conflicts with existing data") -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise BillingError(message, 409) from error


def _resident(db: Session, resident_id: int, lock: bool = False) -> ResidentProfile:
    query = select(ResidentProfile).where(ResidentProfile.id == resident_id)
    if lock:
        query = query.with_for_update()
    profile = db.scalar(query)
    if profile is None:
        raise BillingError("Resident profile not found", 404)
    return profile


def _allocation(db: Session, allocation_id: int, resident_id: int, lock: bool = False) -> Allocation:
    query = select(Allocation).where(Allocation.id == allocation_id)
    if lock:
        query = query.with_for_update()
    allocation = db.scalar(query)
    if allocation is None:
        raise BillingError("Allocation not found", 404)
    if allocation.resident_id != resident_id:
        raise BillingError("Allocation does not belong to the selected resident", 422)
    if allocation.status == "Cancelled":
        raise BillingError("Charges cannot be recorded against a cancelled allocation", 409)
    return allocation


def _config_out(item: RentConfiguration) -> dict:
    return {
        "id": item.id,
        "building_id": item.building_id,
        "building_name": item.building.name,
        "room_type": item.room_type,
        "monthly_rent": item.monthly_rent,
        "effective_from": item.effective_from,
        "effective_until": item.effective_until,
        "is_active": item.is_active,
        "created_by": item.created_by,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def create_rent_configuration(db: Session, values: dict, actor: User) -> dict:
    try:
        building = db.scalar(select(Building).where(Building.id == values["building_id"]).with_for_update())
        if building is None:
            raise BillingError("Building not found", 404)
        _ensure_no_config_overlap(db, values["building_id"], values.get("room_type"), values["effective_from"], values.get("effective_until"))
        item = RentConfiguration(**values, created_by=actor.id)
        db.add(item)
        _commit(db, "A rent configuration already exists for an overlapping effective period")
        db.refresh(item)
        return _config_out(db.scalar(select(RentConfiguration).options(joinedload(RentConfiguration.building)).where(RentConfiguration.id == item.id)))
    except Exception:
        db.rollback()
        raise


def _ensure_no_config_overlap(
    db: Session,
    building_id: int,
    room_type: str | None,
    start: date,
    end: date | None,
    exclude_id: int | None = None,
) -> None:
    same_scope = RentConfiguration.room_type.is_(None) if room_type is None else RentConfiguration.room_type == room_type
    overlap_filters = [
        or_(RentConfiguration.effective_until.is_(None), RentConfiguration.effective_until >= start),
    ]
    if end is not None:
        overlap_filters.append(RentConfiguration.effective_from <= end)
    overlaps = and_(*overlap_filters)
    query = select(RentConfiguration.id).where(
        RentConfiguration.building_id == building_id,
        same_scope,
        RentConfiguration.is_active.is_(True),
        overlaps,
    )
    if exclude_id is not None:
        query = query.where(RentConfiguration.id != exclude_id)
    if db.scalar(query.limit(1)) is not None:
        raise BillingError("Rent configurations for the same building and room type cannot overlap", 409)


def list_rent_configurations(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    building_id: int | None = None,
    room_type: str | None = None,
    active_on: date | None = None,
    allowed_building_ids: list[int] | None = None,
):
    query = select(RentConfiguration)
    if allowed_building_ids is not None:
        query = query.where(RentConfiguration.building_id.in_(allowed_building_ids))
    if building_id is not None:
        query = query.where(RentConfiguration.building_id == building_id)
    if room_type is not None:
        query = query.where(or_(RentConfiguration.room_type == room_type, RentConfiguration.room_type.is_(None)))
    if active_on is not None:
        query = query.where(
            RentConfiguration.is_active.is_(True),
            RentConfiguration.effective_from <= active_on,
            or_(RentConfiguration.effective_until.is_(None), RentConfiguration.effective_until >= active_on),
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query.options(joinedload(RentConfiguration.building))
        .order_by(RentConfiguration.building_id, RentConfiguration.room_type, RentConfiguration.effective_from.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).unique().all()
    return {"items": [_config_out(item) for item in items], "total": total, "page": page, "page_size": page_size, "pages": ceil(total / page_size) if total else 0}


def get_rent_configuration(db: Session, config_id: int) -> dict:
    item = db.scalar(
        select(RentConfiguration)
        .options(joinedload(RentConfiguration.building))
        .where(RentConfiguration.id == config_id)
    )
    if item is None:
        raise BillingError("Rent configuration not found", 404)
    return _config_out(item)


def update_rent_configuration(db: Session, config_id: int, values: dict, actor: User) -> dict:
    """Create an effective-dated successor; prior rate rows remain historical records."""
    try:
        current = db.scalar(
            select(RentConfiguration).where(RentConfiguration.id == config_id).with_for_update()
        )
        if current is None:
            raise BillingError("Rent configuration not found", 404)
        if not current.is_active:
            raise BillingError("Inactive rent configurations cannot be revised", 409)
        db.scalar(select(Building).where(Building.id == current.building_id).with_for_update())
        effective_from = values["effective_from"]
        if effective_from <= current.effective_from:
            raise BillingError("A replacement rent rate must start after the existing rate starts", 422)
        if current.effective_until is not None and current.effective_until < effective_from:
            pass
        else:
            current.effective_until = effective_from - timedelta(days=1)
        _ensure_no_config_overlap(
            db,
            current.building_id,
            current.room_type,
            effective_from,
            values.get("effective_until"),
            exclude_id=current.id,
        )
        successor = RentConfiguration(
            building_id=current.building_id,
            room_type=current.room_type,
            monthly_rent=values["monthly_rent"],
            effective_from=effective_from,
            effective_until=values.get("effective_until"),
            created_by=actor.id,
        )
        db.add(successor)
        _commit(db, "A rent configuration already exists for an overlapping effective period")
        db.refresh(successor)
        result = db.scalar(
            select(RentConfiguration).options(joinedload(RentConfiguration.building)).where(RentConfiguration.id == successor.id)
        )
        return _config_out(result)
    except Exception:
        db.rollback()
        raise


def _month_bounds(year: int, month: int) -> tuple[date, date, int]:
    days = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, days), days


def _allocation_days(allocation: Allocation, year: int, month: int) -> tuple[list[date], int]:
    month_start, month_end, days_in_month = _month_bounds(year, month)
    last_occupied = allocation.actual_check_out_date if allocation.status == "Completed" else month_end
    first_occupied = max(allocation.check_in_date, month_start)
    last_occupied = min(last_occupied or month_end, month_end)
    if first_occupied > last_occupied:
        return [], days_in_month
    occupied_days = (last_occupied - first_occupied).days + 1
    return [first_occupied + timedelta(days=offset) for offset in range(occupied_days)], days_in_month


def _rent_for_day(db: Session, allocation: Allocation, day: date) -> RentConfiguration:
    room = allocation.bed.room
    floor = room.floor
    query = select(RentConfiguration).where(
        RentConfiguration.building_id == floor.building_id,
        or_(RentConfiguration.room_type == room.room_type, RentConfiguration.room_type.is_(None)),
        RentConfiguration.effective_from <= day,
        RentConfiguration.is_active.is_(True),
        or_(RentConfiguration.effective_until.is_(None), RentConfiguration.effective_until >= day),
    )
    options = db.scalars(query.order_by(RentConfiguration.effective_from.desc())).all()
    for item in options:
        if item.room_type == room.room_type:
            return item
    for item in options:
        if item.room_type is None:
            return item
    raise BillingError(
        f"No rent configuration applies to building {floor.building_id}, room type {room.room_type}, on {day.isoformat()}",
        409,
    )


def create_charge(db: Session, values: dict, actor: User) -> dict:
    try:
        resident = _resident(db, values["resident_id"], lock=True)
        selected = _allocation(db, values["allocation_id"], resident.id, lock=True)
        ensure_building_access(db, actor, selected.bed.room.floor.building_id)
        year, month = values["billing_year"], values["billing_month"]
        description = values.get("description")
        rate_snapshot = None
        amount = values.get("amount")
        due_date = values.get("due_date") or _month_bounds(year, month)[1]
        if values["charge_type"] == "Rent":
            dates, _ = _allocation_days(selected, year, month)
            if not dates:
                raise BillingError("The selected allocation has no billable occupancy in that month", 422)
            month_days = calendar.monthrange(year, month)[1]
            rent_total = ZERO
            snapshots: dict[int, dict] = {}
            for day in dates:
                config = _rent_for_day(db, selected, day)
                daily_amount = config.monthly_rent / Decimal(month_days)
                rent_total += daily_amount
                snapshot = snapshots.setdefault(config.id, {
                    "rent_configuration_id": config.id,
                    "building_id": config.building_id,
                    "room_type": config.room_type,
                    "monthly_rent": str(config.monthly_rent),
                    "occupied_days": 0,
                })
                snapshot["occupied_days"] += 1
            amount = rent_total.quantize(CENT, rounding=ROUND_HALF_UP)
            if amount <= ZERO:
                raise BillingError("The prorated rent is below the minimum currency precision", 422)
            description = description or f"Accommodation rent for {calendar.month_name[month]} {year}; {len(dates)} occupied calendar day(s), prorated by actual month length."
            rate_snapshot = list(snapshots.values())
        else:
            first_day, last_day, _ = _month_bounds(year, month)
            end = selected.actual_check_out_date if selected.status == "Completed" else _month_bounds(year, month)[1]
            if selected.check_in_date > last_day or end < first_day:
                raise BillingError("The selected allocation does not overlap the billing month", 422)
            if values["entry_type"] == "Deduction" and actor.role != UserRole.ADMIN:
                raise BillingError("Only Admins may record financial deductions", 403)
            description = description or f"{values['charge_type']} charge for {calendar.month_name[month]} {year}"

        item = ResidentCharge(
            resident_id=resident.id,
            allocation_id=selected.id,
            charge_type=values["charge_type"],
            entry_type=values["entry_type"],
            description=description,
            amount=amount,
            billing_month=month,
            billing_year=year,
            due_date=due_date,
            status="Overdue" if due_date < date.today() else "Pending",
            rent_rate_snapshot=rate_snapshot,
            created_by=actor.id,
        )
        db.add(item)
        try:
            db.flush()
        except IntegrityError as error:
            db.rollback()
            raise BillingError(
                "A monthly rent charge already exists or the charge conflicts with existing data",
                409,
            ) from error
        if item.charge_type == "Rent" and item.entry_type == "Charge":
            from app.services.notifications import add_notification

            add_notification(
                db,
                user_id=resident.user_id,
                notification_type="billing",
                title="Rent charge posted",
                message=(
                    f"A rent charge of INR {item.amount} has been posted. "
                    f"Payment is due by {item.due_date}."
                ),
                related_entity_type="resident_charge",
                related_entity_id=item.id,
                dedupe_key=f"rent-charge:{item.id}:user:{resident.user_id}",
            )
        _commit(db, "A monthly rent charge already exists or the charge conflicts with existing data")
        db.refresh(item)
        financial = _resident_charge_financials(db, resident.id).get(item.id)
        return _charge_out(item, financial)
    except Exception:
        db.rollback()
        raise


def _charge_out(item: ResidentCharge, financial: dict | None = None) -> dict:
    if financial is None:
        paid = sum((allocation.amount for allocation in item.payment_allocations), ZERO)
        outstanding = max(ZERO, (item.amount - paid).quantize(CENT))
        status_value = _charge_status(item, paid, outstanding)
    else:
        paid = financial["amount_paid"]
        outstanding = financial["outstanding_amount"]
        status_value = financial["status"]
    return {
        "id": item.id,
        "resident_id": item.resident_id,
        "resident_name": item.resident.user.full_name,
        "allocation_id": item.allocation_id,
        "charge_type": item.charge_type,
        "entry_type": item.entry_type,
        "description": item.description,
        "amount": item.amount,
        "billing_month": item.billing_month,
        "billing_year": item.billing_year,
        "due_date": item.due_date,
        "status": status_value,
        "amount_paid": paid.quantize(CENT),
        "outstanding_amount": outstanding,
        "rent_rate_snapshot": item.rent_rate_snapshot,
        "created_by": item.created_by,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def _charge_status(item: ResidentCharge, paid: Decimal, outstanding: Decimal) -> str:
    if outstanding <= ZERO:
        return "Paid"
    if item.due_date is not None and item.due_date < date.today():
        return "Overdue"
    if paid > ZERO:
        return "Partially Paid"
    return "Pending"


def _resident_charge_financials(
    db: Session,
    resident_id: int,
    allowed_building_ids: list[int] | None = None,
) -> dict[int, dict]:
    charges = db.scalars(
        _charge_query(
            resident_id=resident_id,
            allowed_building_ids=allowed_building_ids,
        )
        .order_by(ResidentCharge.due_date, ResidentCharge.id)
    ).all()
    if not charges:
        return {}
    charge_ids = [charge.id for charge in charges]
    allocated_rows = db.execute(
        select(PaymentAllocation.charge_id, func.sum(PaymentAllocation.amount))
        .join(Payment, Payment.id == PaymentAllocation.payment_id)
        .where(
            Payment.resident_id == resident_id,
            Payment.status == "Completed",
            PaymentAllocation.charge_id.in_(charge_ids),
        )
        .group_by(PaymentAllocation.charge_id)
    ).all()
    paid_by_charge = {charge_id: Decimal(amount) for charge_id, amount in allocated_rows}
    allocation_totals = dict(
        db.execute(
            select(PaymentAllocation.payment_id, func.sum(PaymentAllocation.amount))
            .group_by(PaymentAllocation.payment_id)
        ).all()
    )
    completed_payments = db.scalars(
        select(Payment).where(Payment.resident_id == resident_id, Payment.status == "Completed")
    ).all()
    unallocated = ZERO
    if allowed_building_ids is None:
        unallocated = sum(
            (
                max(ZERO, (payment.amount - Decimal(allocation_totals.get(payment.id, ZERO))).quantize(CENT))
                for payment in completed_payments
            ),
            ZERO,
        )
    deductions = db.scalar(
        select(func.coalesce(func.sum(ResidentCharge.amount), 0)).where(
            ResidentCharge.id.in_(charge_ids),
            ResidentCharge.entry_type == "Deduction",
        )
    )
    credit = Decimal(deductions or ZERO)
    result: dict[int, dict] = {}
    for charge in charges:
        if charge.entry_type == "Deduction":
            result[charge.id] = {
                "amount_paid": ZERO,
                "outstanding_amount": ZERO,
                "status": "Paid",
            }
            continue
        paid = min(charge.amount, paid_by_charge.get(charge.id, ZERO))
        outstanding = max(ZERO, (charge.amount - paid).quantize(CENT))
        legacy_paid = min(outstanding, unallocated)
        paid += legacy_paid
        unallocated = (unallocated - legacy_paid).quantize(CENT)
        outstanding = (outstanding - legacy_paid).quantize(CENT)
        credit_used = min(outstanding, credit)
        credit = (credit - credit_used).quantize(CENT)
        outstanding = max(ZERO, (outstanding - credit_used).quantize(CENT))
        result[charge.id] = {
            "amount_paid": paid.quantize(CENT),
            "outstanding_amount": outstanding,
            "status": _charge_status(charge, paid, outstanding),
        }
    return result


def _page(items, total: int, page: int, page_size: int):
    return {"items": items, "total": total, "page": page, "page_size": page_size, "pages": ceil(total / page_size) if total else 0}


def _charge_query(
    *,
    resident_id=None,
    billing_month=None,
    billing_year=None,
    building_id=None,
    charge_type=None,
    allowed_building_ids=None,
    due_date_from=None,
    due_date_to=None,
):
    query = select(ResidentCharge)
    if resident_id is not None:
        query = query.where(ResidentCharge.resident_id == resident_id)
    if billing_month is not None:
        query = query.where(ResidentCharge.billing_month == billing_month)
    if billing_year is not None:
        query = query.where(ResidentCharge.billing_year == billing_year)
    if charge_type is not None:
        query = query.where(ResidentCharge.charge_type == charge_type)
    if due_date_from is not None:
        query = query.where(ResidentCharge.due_date >= due_date_from)
    if due_date_to is not None:
        query = query.where(ResidentCharge.due_date <= due_date_to)
    if building_id is not None or allowed_building_ids is not None:
        query = query.join(Allocation, ResidentCharge.allocation_id == Allocation.id).join(Bed, Allocation.bed_id == Bed.id).join(Room, Bed.room_id == Room.id).join(Floor, Room.floor_id == Floor.id)
        if building_id is not None:
            query = query.where(Floor.building_id == building_id)
        if allowed_building_ids is not None:
            query = query.where(Floor.building_id.in_(allowed_building_ids))
    return query


def list_charges(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    resident_id: int | None = None,
    billing_month: int | None = None,
    billing_year: int | None = None,
    building_id: int | None = None,
    charge_type: str | None = None,
    status: str | None = None,
    allowed_building_ids: list[int] | None = None,
    due_date_from: date | None = None,
    due_date_to: date | None = None,
    outstanding_only: bool = False,
):
    query = _charge_query(
        resident_id=resident_id,
        billing_month=billing_month,
        billing_year=billing_year,
        building_id=building_id,
        charge_type=charge_type,
        allowed_building_ids=allowed_building_ids,
        due_date_from=due_date_from,
        due_date_to=due_date_to,
    ).options(joinedload(ResidentCharge.resident).joinedload(ResidentProfile.user), joinedload(ResidentCharge.payment_allocations))
    rows = db.scalars(
        query.order_by(ResidentCharge.billing_year.desc(), ResidentCharge.billing_month.desc(), ResidentCharge.id.desc())
    ).unique().all()
    financials: dict[int, dict] = {}
    for resident_id in {item.resident_id for item in rows}:
        financials.update(_resident_charge_financials(db, resident_id, allowed_building_ids))
    result = [_charge_out(item, financials.get(item.id)) for item in rows]
    if outstanding_only:
        result = [item for item in result if item["outstanding_amount"] > ZERO]
    if status is not None:
        result = [item for item in result if item["status"] == status]
    total = len(result)
    start = (page - 1) * page_size
    return _page(result[start : start + page_size], total, page, page_size)


def get_charge(
    db: Session,
    charge_id: int,
    allowed_building_ids: list[int] | None = None,
) -> dict:
    item = db.scalar(
        select(ResidentCharge)
        .options(
            joinedload(ResidentCharge.resident).joinedload(ResidentProfile.user),
            joinedload(ResidentCharge.payment_allocations),
        )
        .where(ResidentCharge.id == charge_id)
    )
    if item is None:
        raise BillingError("Charge not found", 404)
    if allowed_building_ids is not None and charge_building_id(db, item.id) not in allowed_building_ids:
        raise BillingError("Charge not found", 404)
    return _charge_out(
        item,
        _resident_charge_financials(db, item.resident_id, allowed_building_ids).get(item.id),
    )


def resident_charges(
    db: Session,
    resident_id: int,
    *,
    allowed_building_ids: list[int] | None = None,
    **filters,
):
    _resident(db, resident_id)
    return list_charges(
        db,
        resident_id=resident_id,
        allowed_building_ids=allowed_building_ids,
        **filters,
    )


def _payment_query(
    *,
    resident_id=None,
    status=None,
    payment_month=None,
    payment_year=None,
    building_id=None,
    allowed_building_ids=None,
    payment_date_from=None,
    payment_date_to=None,
):
    query = select(Payment)
    if resident_id is not None:
        query = query.where(Payment.resident_id == resident_id)
    if status is not None:
        query = query.where(Payment.status == status)
    if payment_month is not None:
        query = query.where(func.extract("month", Payment.payment_date) == payment_month)
    if payment_year is not None:
        query = query.where(func.extract("year", Payment.payment_date) == payment_year)
    if payment_date_from is not None:
        query = query.where(Payment.payment_date >= payment_date_from)
    if payment_date_to is not None:
        query = query.where(Payment.payment_date <= payment_date_to)
    if building_id is not None or allowed_building_ids is not None:
        payment_ids = (
            select(PaymentAllocation.payment_id)
            .join(ResidentCharge, PaymentAllocation.charge_id == ResidentCharge.id)
            .join(Allocation, ResidentCharge.allocation_id == Allocation.id)
            .join(Bed, Allocation.bed_id == Bed.id)
            .join(Room, Bed.room_id == Room.id)
            .join(Floor, Room.floor_id == Floor.id)
        )
        if building_id is not None:
            payment_ids = payment_ids.where(Floor.building_id == building_id)
        if allowed_building_ids is not None:
            payment_ids = payment_ids.where(Floor.building_id.in_(allowed_building_ids))
        query = query.where(Payment.id.in_(payment_ids))
    return query


def _payment_out(item: Payment, visible_building_ids: list[int] | None = None) -> dict:
    visible_allocations = [
        allocation
        for allocation in item.allocations
        if visible_building_ids is None
        or allocation.charge.allocation.bed.room.floor.building_id in visible_building_ids
    ]
    return {
        "id": item.id,
        "resident_id": item.resident_id,
        "resident_name": item.resident.user.full_name,
        "amount": (
            item.amount
            if visible_building_ids is None
            else sum((allocation.amount for allocation in visible_allocations), ZERO).quantize(CENT)
        ),
        "payment_date": item.payment_date,
        "payment_method": item.payment_method,
        "reference_number": item.reference_number,
        "notes": item.notes,
        "status": item.status,
        "allocations": [
            {"charge_id": allocation.charge_id, "amount": allocation.amount}
            for allocation in visible_allocations
        ],
        "recorded_by": item.recorded_by,
        "created_at": item.created_at,
    }


def list_payments(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    resident_id: int | None = None,
    status: str | None = None,
    payment_month: int | None = None,
    payment_year: int | None = None,
    building_id: int | None = None,
    allowed_building_ids: list[int] | None = None,
    payment_date_from: date | None = None,
    payment_date_to: date | None = None,
):
    query = _payment_query(
        resident_id=resident_id,
        status=status,
        payment_month=payment_month,
        payment_year=payment_year,
        building_id=building_id,
        allowed_building_ids=allowed_building_ids,
        payment_date_from=payment_date_from,
        payment_date_to=payment_date_to,
    )
    options = _payment_allocation_options()
    if building_id is not None or allowed_building_ids is not None:
        visible_building_ids = (
            [building_id]
            if allowed_building_ids is None
            else [item for item in allowed_building_ids if building_id is None or item == building_id]
        )
        rows = db.scalars(
            query.options(*options).order_by(Payment.payment_date.desc(), Payment.id.desc())
        ).unique().all()
        scoped = [_payment_out(item, visible_building_ids) for item in rows]
        scoped = [item for item in scoped if item["allocations"]]
        total = len(scoped)
        start = (page - 1) * page_size
        return _page(scoped[start : start + page_size], total, page, page_size)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query.options(*options).order_by(Payment.payment_date.desc(), Payment.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).unique().all()
    return _page([_payment_out(item) for item in items], total, page, page_size)


def _payment_allocation_options():
    return (
        joinedload(Payment.resident).joinedload(ResidentProfile.user),
        joinedload(Payment.allocations)
        .joinedload(PaymentAllocation.charge)
        .joinedload(ResidentCharge.allocation)
        .joinedload(Allocation.bed)
        .joinedload(Bed.room)
        .joinedload(Room.floor),
    )


def _signed_charge_total(
    db: Session,
    *,
    resident_id=None,
    billing_month=None,
    billing_year=None,
    building_id=None,
    allowed_building_ids=None,
) -> Decimal:
    items = db.scalars(
        _charge_query(
            resident_id=resident_id,
            billing_month=billing_month,
            billing_year=billing_year,
            building_id=building_id,
            allowed_building_ids=allowed_building_ids,
        )
    ).all()
    total = sum((item.amount if item.entry_type == "Charge" else -item.amount for item in items), ZERO)
    return total.quantize(CENT)


def _payment_total(
    db: Session,
    *,
    resident_id=None,
    status="Completed",
    payment_month=None,
    payment_year=None,
    building_id=None,
    allowed_building_ids=None,
) -> Decimal:
    if building_id is not None or allowed_building_ids is not None:
        query = (
            select(func.coalesce(func.sum(PaymentAllocation.amount), 0))
            .join(Payment, Payment.id == PaymentAllocation.payment_id)
            .join(ResidentCharge, ResidentCharge.id == PaymentAllocation.charge_id)
            .join(Allocation, ResidentCharge.allocation_id == Allocation.id)
            .join(Bed, Allocation.bed_id == Bed.id)
            .join(Room, Bed.room_id == Room.id)
            .join(Floor, Room.floor_id == Floor.id)
            .where(Payment.status == status)
        )
        if resident_id is not None:
            query = query.where(Payment.resident_id == resident_id)
        if payment_month is not None:
            query = query.where(func.extract("month", Payment.payment_date) == payment_month)
        if payment_year is not None:
            query = query.where(func.extract("year", Payment.payment_date) == payment_year)
        if building_id is not None:
            query = query.where(Floor.building_id == building_id)
        if allowed_building_ids is not None:
            query = query.where(Floor.building_id.in_(allowed_building_ids))
        return Decimal(db.scalar(query) or ZERO).quantize(CENT)
    items = db.scalars(
        _payment_query(
            resident_id=resident_id,
            status=status,
            payment_month=payment_month,
            payment_year=payment_year,
            building_id=building_id,
            allowed_building_ids=allowed_building_ids,
        )
    ).all()
    return sum((item.amount for item in items), ZERO).quantize(CENT)


def _all_time_balance(
    db: Session,
    resident_id: int,
    allowed_building_ids: list[int] | None = None,
) -> tuple[Decimal, Decimal, Decimal]:
    billed = _signed_charge_total(
        db, resident_id=resident_id, allowed_building_ids=allowed_building_ids
    )
    paid = _payment_total(
        db, resident_id=resident_id, allowed_building_ids=allowed_building_ids
    )
    return billed, paid, (billed - paid).quantize(CENT)


def create_payment(db: Session, values: dict, actor: User) -> dict:
    try:
        values = values.copy()
        target_charge_id = values.pop("charge_id", None)
        resident = _resident(db, values["resident_id"], lock=True)
        if target_charge_id is not None:
            target_charge = db.scalar(
                select(ResidentCharge).where(
                    ResidentCharge.id == target_charge_id,
                    ResidentCharge.resident_id == resident.id,
                )
            )
            if target_charge is None:
                raise BillingError("Charge not found for the selected resident", 404)
            target_building_id = target_charge.allocation.bed.room.floor.building_id
            ensure_building_access(db, actor, target_building_id)
        if actor.role == UserRole.ACCOMMODATION_MANAGER and target_charge_id is None:
            raise BillingError("Select an assigned-building charge for this payment", 422)
        status_value = values["status"]
        allowed_building_ids = assigned_building_ids(db, actor)
        balances = _resident_charge_financials(db, resident.id, allowed_building_ids)
        _, _, balance = _all_time_balance(db, resident.id, allowed_building_ids)
        if values["amount"] > balance:
            raise BillingError("Payment exceeds the outstanding balance", 409)
        if target_charge_id is not None and values["amount"] > balances[target_charge_id]["outstanding_amount"]:
            raise BillingError("Payment exceeds the selected charge balance", 409)
        item = Payment(**values, recorded_by=actor.id)
        db.add(item)
        db.flush()
        charges = db.scalars(
            _charge_query(
                resident_id=resident.id,
                allowed_building_ids=allowed_building_ids,
            )
            .where(ResidentCharge.entry_type == "Charge")
            .order_by(ResidentCharge.due_date, ResidentCharge.id)
            .with_for_update()
        ).unique().all()
        if target_charge_id is not None:
            charges = [charge for charge in charges if charge.id == target_charge_id]
            if not charges:
                raise BillingError("Charge not found for the selected resident", 404)
        remaining = values["amount"]
        for charge in charges:
            charge_balance = balances.get(charge.id, {}).get("outstanding_amount", ZERO)
            applied = min(remaining, charge_balance)
            if applied > ZERO:
                db.add(PaymentAllocation(payment_id=item.id, charge_id=charge.id, amount=applied))
                remaining = (remaining - applied).quantize(CENT)
                if status_value == "Completed":
                    amount_paid = balances[charge.id]["amount_paid"] + applied
                    charge.status = _charge_status(
                        charge,
                        amount_paid,
                        (charge_balance - applied).quantize(CENT),
                    )
            if remaining <= ZERO:
                break
        if remaining > ZERO:
            raise BillingError("Payment could not be allocated to outstanding charges", 409)
        _commit(db, "Payment reference number already exists")
        saved = db.scalar(
            select(Payment)
            .options(
                joinedload(Payment.resident).joinedload(ResidentProfile.user),
                joinedload(Payment.allocations),
            )
            .where(Payment.id == item.id)
        )
        return _payment_out(saved)
    except Exception:
        db.rollback()
        raise


def get_payment(db: Session, payment_id: int) -> dict:
    item = db.scalar(
        select(Payment)
        .options(*_payment_allocation_options())
        .where(Payment.id == payment_id)
    )
    if item is None:
        raise BillingError("Payment not found", 404)
    return _payment_out(item)


def get_payment_for_manager(db: Session, payment_id: int, allowed_building_ids: list[int]) -> dict:
    item = db.scalar(
        select(Payment)
        .options(*_payment_allocation_options())
        .where(
            Payment.id == payment_id,
            Payment.id.in_(
                select(PaymentAllocation.payment_id)
                .join(ResidentCharge, PaymentAllocation.charge_id == ResidentCharge.id)
                .join(Allocation, ResidentCharge.allocation_id == Allocation.id)
                .join(Bed, Allocation.bed_id == Bed.id)
                .join(Room, Bed.room_id == Room.id)
                .join(Floor, Room.floor_id == Floor.id)
                .where(Floor.building_id.in_(allowed_building_ids))
            ),
        )
    )
    if item is None:
        raise BillingError("Payment not found", 404)
    return _payment_out(item, allowed_building_ids)


def generate_rent_charges(
    db: Session,
    *,
    billing_month: int,
    billing_year: int,
    building_id: int | None,
    actor: User,
    allowed_building_ids: list[int] | None = None,
):
    month_start, month_end, _ = _month_bounds(billing_year, billing_month)
    query = (
        select(Allocation)
        .join(Bed, Allocation.bed_id == Bed.id)
        .join(Room, Bed.room_id == Room.id)
        .join(Floor, Room.floor_id == Floor.id)
        .where(
            Allocation.status.in_(["Active", "Completed"]),
            Allocation.check_in_date <= month_end,
            or_(Allocation.actual_check_out_date.is_(None), Allocation.actual_check_out_date >= month_start),
        )
        .options(
            joinedload(Allocation.bed).joinedload(Bed.room).joinedload(Room.floor),
            joinedload(Allocation.resident).joinedload(ResidentProfile.user),
        )
        .order_by(Allocation.id)
    )
    if building_id is not None:
        query = query.where(Floor.building_id == building_id)
    if allowed_building_ids is not None:
        query = query.where(Floor.building_id.in_(allowed_building_ids))
    allocations = db.scalars(query).unique().all()
    created: list[dict] = []
    skipped = 0
    errors: list[str] = []
    for allocation in allocations:
        try:
            charge = create_charge(
                db,
                {
                    "resident_id": allocation.resident_id,
                    "allocation_id": allocation.id,
                    "charge_type": "Rent",
                    "entry_type": "Charge",
                    "description": None,
                    "amount": None,
                    "billing_month": billing_month,
                    "billing_year": billing_year,
                    "due_date": month_end,
                },
                actor=actor,
            )
            created.append(charge)
        except BillingError as error:
            if error.status_code == 409 and "monthly rent charge already exists" in error.message.lower():
                skipped += 1
            else:
                errors.append(f"Allocation {allocation.id}: {error.message}")
    return {
        "billing_month": billing_month,
        "billing_year": billing_year,
        "created_count": len(created),
        "skipped_count": skipped,
        "failed_count": len(errors),
        "charges": created,
        "errors": errors,
    }


def resident_statement(
    db: Session,
    resident_id: int,
    *,
    billing_month: int | None = None,
    billing_year: int | None = None,
    page: int = 1,
    page_size: int = 50,
    allowed_building_ids: list[int] | None = None,
):
    resident = db.scalar(select(ResidentProfile).options(joinedload(ResidentProfile.user)).where(ResidentProfile.id == resident_id))
    if resident is None:
        raise BillingError("Resident profile not found", 404)
    charges = list_charges(
        db, page=page, page_size=page_size, resident_id=resident_id,
        billing_month=billing_month, billing_year=billing_year,
        allowed_building_ids=allowed_building_ids,
    )
    payments = list_payments(
        db, page=page, page_size=page_size, resident_id=resident_id,
        payment_month=billing_month, payment_year=billing_year,
        allowed_building_ids=allowed_building_ids,
    )
    filtered_billed = _signed_charge_total(
        db, resident_id=resident_id, billing_month=billing_month, billing_year=billing_year,
        allowed_building_ids=allowed_building_ids,
    )
    filtered_paid = _payment_total(
        db, resident_id=resident_id, payment_month=billing_month, payment_year=billing_year,
        allowed_building_ids=allowed_building_ids,
    )
    _, _, balance = _all_time_balance(db, resident_id, allowed_building_ids)
    all_charges = list_charges(
        db, page=1, page_size=100000, resident_id=resident_id,
        allowed_building_ids=allowed_building_ids,
    )["items"]
    overdue = sum((item["outstanding_amount"] for item in all_charges if item["status"] == "Overdue"), ZERO)
    return {
        "resident_id": resident.id,
        "resident_name": resident.user.full_name,
        "employee_id": resident.employee_id,
        "billing_month": billing_month,
        "billing_year": billing_year,
        "charges": charges,
        "payments": payments,
        "total_billed": filtered_billed,
        "total_completed_payments": filtered_paid,
        "outstanding_balance": balance,
        "overdue_amount": overdue.quantize(CENT),
    }


def billing_summary(
    db: Session,
    *,
    billing_month: int | None = None,
    billing_year: int | None = None,
    building_id: int | None = None,
    allowed_building_ids: list[int] | None = None,
):
    billed = _signed_charge_total(
        db, billing_month=billing_month, billing_year=billing_year, building_id=building_id,
        allowed_building_ids=allowed_building_ids,
    )
    paid = _payment_total(
        db, payment_month=billing_month, payment_year=billing_year, building_id=building_id,
        allowed_building_ids=allowed_building_ids,
    )
    resident_query = _charge_query(
        billing_month=billing_month, billing_year=billing_year, building_id=building_id,
        allowed_building_ids=allowed_building_ids,
    )
    resident_subquery = resident_query.subquery()
    resident_ids = select(resident_subquery.c.resident_id)
    residents = set(db.scalars(resident_ids).all())
    balances = [
        _all_time_balance(db, resident_id, allowed_building_ids)[2]
        for resident_id in residents
    ]
    all_charge_rows = db.scalars(
        _charge_query(
            billing_month=billing_month, billing_year=billing_year, building_id=building_id,
            allowed_building_ids=allowed_building_ids,
        )
        .options(
            joinedload(ResidentCharge.payment_allocations),
            joinedload(ResidentCharge.resident).joinedload(ResidentProfile.user),
        )
    ).unique().all()
    financials: dict[int, dict] = {}
    for resident_id in {item.resident_id for item in all_charge_rows}:
        financials.update(_resident_charge_financials(db, resident_id))
    overdue = sum(
        (
            _charge_out(item, financials.get(item.id))["outstanding_amount"]
            for item in all_charge_rows
            if _charge_out(item, financials.get(item.id))["status"] == "Overdue"
        ),
        ZERO,
    )
    return {
        "billing_month": billing_month,
        "billing_year": billing_year,
        "building_id": building_id,
        "total_billed": billed,
        "total_completed_payments": paid,
        "outstanding_balance": (billed - paid).quantize(CENT),
        "residents_with_balance": sum(1 for balance in balances if balance > ZERO),
        "overdue_amount": overdue.quantize(CENT),
    }
