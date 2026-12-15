from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user, require_roles
from app.database.session import get_db
from app.models.resident import ResidentProfile
from app.models.user import User, UserRole
from app.schemas.billing import (
    BillingManagerOut,
    BillingSummary,
    BuildingBillingAssignmentCreate,
    BuildingBillingAssignmentOut,
    PaymentCreate,
    PaymentOut,
    PaymentPage,
    ResidentChargeCreate,
    ResidentChargeOut,
    ResidentChargePage,
    ResidentStatement,
    RentGenerationRequest,
    RentGenerationResult,
    RentConfigurationCreate,
    RentConfigurationOut,
    RentConfigurationPage,
    RentConfigurationUpdate,
)
from app.services import billing as service

router = APIRouter(prefix="/billing", tags=["billing"])
operators = require_roles(UserRole.ADMIN, UserRole.ACCOMMODATION_MANAGER)
admin = require_roles(UserRole.ADMIN)


def run(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except service.BillingError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from error


def _check_period(month: int | None, year: int | None) -> None:
    if (month is None) != (year is None):
        raise HTTPException(status_code=422, detail="billing_month and billing_year must be provided together")


def _accessible_resident_id(db: Session, user: User, requested: int | None) -> int | None:
    if user.role != UserRole.RESIDENT:
        return requested
    own_profile_id = db.query(ResidentProfile.id).filter(ResidentProfile.user_id == user.id).scalar()
    if own_profile_id is None:
        raise HTTPException(status_code=404, detail="Resident profile not found")
    if requested is not None and requested != own_profile_id:
        raise HTTPException(status_code=404, detail="Resident profile not found")
    return own_profile_id


def _building_scope(db: Session, user: User, building_id: int | None = None) -> list[int] | None:
    allowed = service.assigned_building_ids(db, user)
    if building_id is not None and allowed is not None and building_id not in allowed:
        raise HTTPException(status_code=404, detail="Building not found")
    return allowed


def _manager_resident_access(db: Session, user: User, resident_id: int, allowed: list[int] | None) -> None:
    if user.role == UserRole.ACCOMMODATION_MANAGER and not service.resident_has_building(
        db, resident_id, allowed or []
    ):
        raise HTTPException(status_code=404, detail="Resident profile not found")


@router.get("/managers", response_model=list[BillingManagerOut])
def get_billing_managers(
    db: Session = Depends(get_db),
    _current_user: User = Depends(admin),
):
    return service.list_managers(db)


@router.get("/manager-assignments", response_model=list[BuildingBillingAssignmentOut])
def get_manager_assignments(
    db: Session = Depends(get_db),
    _current_user: User = Depends(admin),
):
    return service.list_manager_building_assignments(db)


@router.post("/manager-assignments", response_model=BuildingBillingAssignmentOut, status_code=201)
def create_manager_assignment(
    data: BuildingBillingAssignmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(admin),
):
    return run(
        service.assign_manager_to_building,
        db,
        data.manager_id,
        data.building_id,
        current_user,
    )


@router.delete("/manager-assignments/{assignment_id}", status_code=204)
def delete_manager_assignment(
    assignment_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(admin),
):
    run(service.remove_manager_building_assignment, db, assignment_id)


@router.get("/buildings")
def get_billing_buildings(
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    return service.list_billing_buildings(db, current_user)


@router.get("/eligible-residents")
def get_billing_residents(
    q: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    residents = service.list_billing_residents(db, current_user)
    if q:
        term = q.strip().casefold()
        residents = [
            item
            for item in residents
            if term in item["user"]["full_name"].casefold()
            or term in item["employee_id"].casefold()
        ]
    total = len(residents)
    start = (page - 1) * page_size
    return {
        "items": residents[start : start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": (total + page_size - 1) // page_size if total else 0,
    }


@router.post("/rent-configurations", response_model=RentConfigurationOut, status_code=201)
def create_rent_configuration(
    data: RentConfigurationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(admin),
):
    return run(service.create_rent_configuration, db, data.model_dump(), current_user)


@router.get("/rent-configurations", response_model=RentConfigurationPage)
def get_rent_configurations(
    building_id: int | None = None,
    room_type: Literal["Single", "Double", "Triple", "Shared"] | None = None,
    active_on: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    allowed_building_ids = _building_scope(db, current_user, building_id)
    return service.list_rent_configurations(
        db, page=page, page_size=page_size, building_id=building_id, room_type=room_type,
        active_on=active_on, allowed_building_ids=allowed_building_ids,
    )


@router.get("/rent-configurations/{config_id}", response_model=RentConfigurationOut)
def get_rent_configuration(
    config_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    item = run(service.get_rent_configuration, db, config_id)
    if current_user.role == UserRole.ACCOMMODATION_MANAGER:
        _building_scope(db, current_user, item["building_id"])
    return item


@router.put("/rent-configurations/{config_id}", response_model=RentConfigurationOut)
def put_rent_configuration(
    config_id: int,
    data: RentConfigurationUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(admin),
):
    return run(service.update_rent_configuration, db, config_id, data.model_dump(), current_user)


@router.post("/charges", response_model=ResidentChargeOut, status_code=201)
def create_charge(
    data: ResidentChargeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    return run(service.create_charge, db, data.model_dump(), current_user)


@router.post("/charges/generate-rent", response_model=RentGenerationResult)
def generate_rent(
    data: RentGenerationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    allowed_building_ids = _building_scope(db, current_user, data.building_id)
    return service.generate_rent_charges(
        db,
        billing_month=data.billing_month,
        billing_year=data.billing_year,
        building_id=data.building_id,
        actor=current_user,
        allowed_building_ids=allowed_building_ids,
    )


@router.get("/charges", response_model=ResidentChargePage)
def get_charges(
    resident_id: int | None = None,
    building_id: int | None = None,
    billing_month: Annotated[int | None, Query(ge=1, le=12)] = None,
    billing_year: Annotated[int | None, Query(ge=2000, le=9999)] = None,
    charge_type: Literal["Rent", "Electricity", "Water", "Maintenance", "Other"] | None = None,
    status: Literal["Pending", "Partially Paid", "Paid", "Overdue"] | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    _check_period(billing_month, billing_year)
    resident_id = _accessible_resident_id(db, current_user, resident_id)
    allowed_building_ids = _building_scope(db, current_user, building_id)
    return service.list_charges(
        db, page=page, page_size=page_size, resident_id=resident_id, billing_month=billing_month,
        billing_year=billing_year, building_id=building_id, charge_type=charge_type,
        status=status,
        allowed_building_ids=allowed_building_ids,
    )


@router.get("/charges/{charge_id}", response_model=ResidentChargeOut)
def get_charge(
    charge_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    allowed_building_ids = None
    if current_user.role == UserRole.ACCOMMODATION_MANAGER:
        allowed_building_ids = service.assigned_building_ids(db, current_user) or []
    charge = run(service.get_charge, db, charge_id, allowed_building_ids)
    if current_user.role == UserRole.RESIDENT:
        _accessible_resident_id(db, current_user, charge["resident_id"])
    return charge


@router.get("/residents/{resident_id}/charges", response_model=ResidentChargePage)
def get_resident_charges(
    resident_id: int,
    billing_month: Annotated[int | None, Query(ge=1, le=12)] = None,
    billing_year: Annotated[int | None, Query(ge=2000, le=9999)] = None,
    charge_type: Literal["Rent", "Electricity", "Water", "Maintenance", "Other"] | None = None,
    status: Literal["Pending", "Partially Paid", "Paid", "Overdue"] | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    _check_period(billing_month, billing_year)
    _accessible_resident_id(db, current_user, resident_id)
    allowed_building_ids = _building_scope(db, current_user)
    _manager_resident_access(db, current_user, resident_id, allowed_building_ids)
    return service.resident_charges(
        db,
        resident_id,
        page=page,
        page_size=page_size,
        billing_month=billing_month,
        billing_year=billing_year,
        charge_type=charge_type,
        status=status,
        allowed_building_ids=allowed_building_ids,
    )


@router.get("/residents/{resident_id}/statement", response_model=ResidentStatement)
def get_statement(
    resident_id: int,
    billing_month: Annotated[int | None, Query(ge=1, le=12)] = None,
    billing_year: Annotated[int | None, Query(ge=2000, le=9999)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    _check_period(billing_month, billing_year)
    _accessible_resident_id(db, current_user, resident_id)
    allowed_building_ids = _building_scope(db, current_user)
    _manager_resident_access(db, current_user, resident_id, allowed_building_ids)
    return run(
        service.resident_statement, db, resident_id, billing_month=billing_month,
        billing_year=billing_year, page=page, page_size=page_size,
        allowed_building_ids=allowed_building_ids,
    )


@router.get("/my-statement", response_model=ResidentStatement)
def get_my_statement(
    billing_month: Annotated[int | None, Query(ge=1, le=12)] = None,
    billing_year: Annotated[int | None, Query(ge=2000, le=9999)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    _check_period(billing_month, billing_year)
    resident_id = _accessible_resident_id(db, current_user, None)
    if resident_id is None:
        raise HTTPException(status_code=403, detail="Only residents can view their own statement")
    return run(
        service.resident_statement,
        db,
        resident_id,
        billing_month=billing_month,
        billing_year=billing_year,
        page=page,
        page_size=page_size,
        allowed_building_ids=None,
    )


@router.post("/payments", response_model=PaymentOut, status_code=201)
def record_payment(
    data: PaymentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    return run(service.create_payment, db, data.model_dump(), current_user)


@router.get("/payments", response_model=PaymentPage)
def get_payments(
    resident_id: int | None = None,
    building_id: int | None = None,
    status: Literal["Pending", "Completed", "Failed"] | None = None,
    payment_month: Annotated[int | None, Query(ge=1, le=12)] = None,
    payment_year: Annotated[int | None, Query(ge=2000, le=9999)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    _check_period(payment_month, payment_year)
    resident_id = _accessible_resident_id(db, current_user, resident_id)
    allowed_building_ids = _building_scope(db, current_user, building_id)
    return service.list_payments(
        db, page=page, page_size=page_size, resident_id=resident_id, status=status,
        payment_month=payment_month, payment_year=payment_year, building_id=building_id,
        allowed_building_ids=allowed_building_ids,
    )


@router.get("/payments/{payment_id}", response_model=PaymentOut)
def get_payment(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    payment = run(service.get_payment, db, payment_id)
    if current_user.role == UserRole.RESIDENT:
        _accessible_resident_id(db, current_user, payment["resident_id"])
    elif current_user.role == UserRole.ACCOMMODATION_MANAGER:
        payment = run(
            service.get_payment_for_manager,
            db,
            payment_id,
            service.assigned_building_ids(db, current_user) or [],
        )
    return payment


@router.get("/summary", response_model=BillingSummary)
def get_summary(
    billing_month: Annotated[int | None, Query(ge=1, le=12)] = None,
    billing_year: Annotated[int | None, Query(ge=2000, le=9999)] = None,
    building_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    _check_period(billing_month, billing_year)
    allowed_building_ids = _building_scope(db, current_user, building_id)
    return service.billing_summary(
        db, billing_month=billing_month, billing_year=billing_year,
        building_id=building_id, allowed_building_ids=allowed_building_ids,
    )
