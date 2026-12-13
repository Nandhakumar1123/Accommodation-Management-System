import calendar
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import ceil

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.allocation import Allocation
from app.models.billing import Payment, RentConfiguration, ResidentCharge
from app.models.property import Bed, Building, Floor, Room
from app.models.resident import ResidentProfile
from app.models.user import User, UserRole

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


class BillingError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code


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
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def create_rent_configuration(db: Session, values: dict) -> dict:
    try:
        building = db.scalar(select(Building).where(Building.id == values["building_id"]).with_for_update())
        if building is None:
            raise BillingError("Building not found", 404)
        _ensure_no_config_overlap(db, values["building_id"], values.get("room_type"), values["effective_from"], values.get("effective_until"))
        item = RentConfiguration(**values)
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
    overlaps = and_(
        or_(RentConfiguration.effective_until.is_(None), RentConfiguration.effective_until >= start),
        or_(end is None, RentConfiguration.effective_from <= end),
    )
    query = select(RentConfiguration.id).where(
        RentConfiguration.building_id == building_id,
        same_scope,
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
):
    query = select(RentConfiguration)
    if building_id is not None:
        query = query.where(RentConfiguration.building_id == building_id)
    if room_type is not None:
        query = query.where(or_(RentConfiguration.room_type == room_type, RentConfiguration.room_type.is_(None)))
    if active_on is not None:
        query = query.where(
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


def update_rent_configuration(db: Session, config_id: int, values: dict) -> dict:
    """Create an effective-dated successor; prior rate rows remain historical records."""
    try:
        current = db.scalar(
            select(RentConfiguration).where(RentConfiguration.id == config_id).with_for_update()
        )
        if current is None:
            raise BillingError("Rent configuration not found", 404)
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


def _occupancy_by_day(db: Session, resident_id: int, year: int, month: int):
    month_start, month_end, days_in_month = _month_bounds(year, month)
    allocations = db.scalars(
        select(Allocation)
        .where(
            Allocation.resident_id == resident_id,
            Allocation.status.in_(["Active", "Completed"]),
            Allocation.check_in_date <= month_end,
        )
        .options(joinedload(Allocation.bed).joinedload(Bed.room).joinedload(Room.floor))
        .order_by(Allocation.check_in_date.desc(), Allocation.id.desc())
        .with_for_update()
    ).unique().all()
    dates: dict[date, Allocation] = {}
    for allocation in allocations:
        last_day = allocation.actual_check_out_date if allocation.status == "Completed" else month_end
        if last_day is None:
            last_day = allocation.expected_check_out_date
        first_day = max(allocation.check_in_date, month_start)
        last_day = min(last_day, month_end)
        if first_day > last_day:
            continue
        current = first_day
        while current <= last_day:
            # If legacy/transfer data overlaps a day, bill it once using the newest allocation.
            dates.setdefault(current, allocation)
            current += timedelta(days=1)
    return dates, days_in_month


def _rent_for_day(db: Session, allocation: Allocation, day: date) -> RentConfiguration:
    room = allocation.bed.room
    floor = room.floor
    query = select(RentConfiguration).where(
        RentConfiguration.building_id == floor.building_id,
        or_(RentConfiguration.room_type == room.room_type, RentConfiguration.room_type.is_(None)),
        RentConfiguration.effective_from <= day,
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
        year, month = values["billing_year"], values["billing_month"]
        description = values.get("description")
        rate_snapshot = None
        amount = values.get("amount")
        if values["charge_type"] == "Rent":
            dates, days_in_month = _occupancy_by_day(db, resident.id, year, month)
            if not dates or selected.id not in {item.id for item in dates.values()}:
                raise BillingError("The selected allocation has no billable occupancy in that month", 422)
            month_days = calendar.monthrange(year, month)[1]
            rent_total = ZERO
            snapshots: dict[int, dict] = {}
            for day, allocation in sorted(dates.items()):
                config = _rent_for_day(db, allocation, day)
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
            rent_rate_snapshot=rate_snapshot,
            created_by=actor.id,
        )
        db.add(item)
        _commit(db, "A monthly rent charge already exists or the charge conflicts with existing data")
        db.refresh(item)
        return _charge_out(item)
    except Exception:
        db.rollback()
        raise


def _charge_out(item: ResidentCharge) -> dict:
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
        "rent_rate_snapshot": item.rent_rate_snapshot,
        "created_by": item.created_by,
        "created_at": item.created_at,
    }


def _page(items, total: int, page: int, page_size: int):
    return {"items": items, "total": total, "page": page, "page_size": page_size, "pages": ceil(total / page_size) if total else 0}


def _charge_query(*, resident_id=None, billing_month=None, billing_year=None, building_id=None, charge_type=None):
    query = select(ResidentCharge)
    if resident_id is not None:
        query = query.where(ResidentCharge.resident_id == resident_id)
    if billing_month is not None:
        query = query.where(ResidentCharge.billing_month == billing_month)
    if billing_year is not None:
        query = query.where(ResidentCharge.billing_year == billing_year)
    if charge_type is not None:
        query = query.where(ResidentCharge.charge_type == charge_type)
    if building_id is not None:
        query = query.join(Allocation, ResidentCharge.allocation_id == Allocation.id).join(Bed, Allocation.bed_id == Bed.id).join(Room, Bed.room_id == Room.id).join(Floor, Room.floor_id == Floor.id).where(Floor.building_id == building_id)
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
):
    query = _charge_query(resident_id=resident_id, billing_month=billing_month, billing_year=billing_year, building_id=building_id, charge_type=charge_type)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(ResidentCharge.billing_year.desc(), ResidentCharge.billing_month.desc(), ResidentCharge.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return _page([_charge_out(item) for item in items], total, page, page_size)


def _payment_query(*, resident_id=None, status=None, payment_month=None, payment_year=None, building_id=None):
    query = select(Payment)
    if resident_id is not None:
        query = query.where(Payment.resident_id == resident_id)
    if status is not None:
        query = query.where(Payment.status == status)
    if payment_month is not None:
        query = query.where(func.extract("month", Payment.payment_date) == payment_month)
    if payment_year is not None:
        query = query.where(func.extract("year", Payment.payment_date) == payment_year)
    if building_id is not None:
        resident_ids = select(Allocation.resident_id).join(Bed, Allocation.bed_id == Bed.id).join(Room, Bed.room_id == Room.id).join(Floor, Room.floor_id == Floor.id).where(Floor.building_id == building_id)
        query = query.where(Payment.resident_id.in_(resident_ids))
    return query


def _payment_out(item: Payment) -> dict:
    return {
        "id": item.id,
        "resident_id": item.resident_id,
        "resident_name": item.resident.user.full_name,
        "amount": item.amount,
        "payment_date": item.payment_date,
        "payment_method": item.payment_method,
        "reference_number": item.reference_number,
        "status": item.status,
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
):
    query = _payment_query(resident_id=resident_id, status=status, payment_month=payment_month, payment_year=payment_year, building_id=building_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.options(joinedload(Payment.resident).joinedload(ResidentProfile.user)).order_by(Payment.payment_date.desc(), Payment.id.desc()).offset((page - 1) * page_size).limit(page_size)).unique().all()
    return _page([_payment_out(item) for item in items], total, page, page_size)


def _signed_charge_total(db: Session, *, resident_id=None, billing_month=None, billing_year=None, building_id=None) -> Decimal:
    items = db.scalars(_charge_query(resident_id=resident_id, billing_month=billing_month, billing_year=billing_year, building_id=building_id)).all()
    total = sum((item.amount if item.entry_type == "Charge" else -item.amount for item in items), ZERO)
    return total.quantize(CENT)


def _payment_total(db: Session, *, resident_id=None, status="Completed", payment_month=None, payment_year=None, building_id=None) -> Decimal:
    items = db.scalars(_payment_query(resident_id=resident_id, status=status, payment_month=payment_month, payment_year=payment_year, building_id=building_id)).all()
    return sum((item.amount for item in items), ZERO).quantize(CENT)


def _all_time_balance(db: Session, resident_id: int) -> tuple[Decimal, Decimal, Decimal]:
    billed = _signed_charge_total(db, resident_id=resident_id)
    paid = _payment_total(db, resident_id=resident_id)
    return billed, paid, (billed - paid).quantize(CENT)


def create_payment(db: Session, values: dict, actor: User) -> dict:
    try:
        resident = _resident(db, values["resident_id"], lock=True)
        status_value = values["status"]
        if status_value in ("Pending", "Completed"):
            billed, paid, balance = _all_time_balance(db, resident.id)
            pending = _payment_total(db, resident_id=resident.id, status="Pending")
            available = max(ZERO, balance - pending)
            if values["amount"] > available:
                raise BillingError("Payment exceeds the outstanding balance", 409)
        item = Payment(**values, recorded_by=actor.id)
        db.add(item)
        _commit(db, "Payment reference number already exists")
        db.refresh(item)
        db.refresh(resident)
        item.resident = resident
        return _payment_out(item)
    except Exception:
        db.rollback()
        raise


def resident_statement(
    db: Session,
    resident_id: int,
    *,
    billing_month: int | None = None,
    billing_year: int | None = None,
    page: int = 1,
    page_size: int = 50,
):
    resident = db.scalar(select(ResidentProfile).options(joinedload(ResidentProfile.user)).where(ResidentProfile.id == resident_id))
    if resident is None:
        raise BillingError("Resident profile not found", 404)
    charges = list_charges(db, page=page, page_size=page_size, resident_id=resident_id, billing_month=billing_month, billing_year=billing_year)
    payments = list_payments(db, page=page, page_size=page_size, resident_id=resident_id, payment_month=billing_month, payment_year=billing_year)
    filtered_billed = _signed_charge_total(db, resident_id=resident_id, billing_month=billing_month, billing_year=billing_year)
    filtered_paid = _payment_total(db, resident_id=resident_id, payment_month=billing_month, payment_year=billing_year)
    _, _, balance = _all_time_balance(db, resident_id)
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
    }


def billing_summary(
    db: Session,
    *,
    billing_month: int | None = None,
    billing_year: int | None = None,
    building_id: int | None = None,
):
    billed = _signed_charge_total(db, billing_month=billing_month, billing_year=billing_year, building_id=building_id)
    paid = _payment_total(db, payment_month=billing_month, payment_year=billing_year, building_id=building_id)
    resident_ids = select(ResidentCharge.resident_id)
    if billing_month is not None:
        resident_ids = resident_ids.where(ResidentCharge.billing_month == billing_month)
    if billing_year is not None:
        resident_ids = resident_ids.where(ResidentCharge.billing_year == billing_year)
    if building_id is not None:
        resident_ids = resident_ids.join(Allocation, ResidentCharge.allocation_id == Allocation.id).join(Bed, Allocation.bed_id == Bed.id).join(Room, Bed.room_id == Room.id).join(Floor, Room.floor_id == Floor.id).where(Floor.building_id == building_id)
    residents = set(db.scalars(resident_ids).all())
    balances = [(_all_time_balance(db, resident_id)[2]) for resident_id in residents]
    return {
        "billing_month": billing_month,
        "billing_year": billing_year,
        "building_id": building_id,
        "total_billed": billed,
        "total_completed_payments": paid,
        "outstanding_balance": (billed - paid).quantize(CENT),
        "residents_with_balance": sum(1 for balance in balances if balance > ZERO),
    }
