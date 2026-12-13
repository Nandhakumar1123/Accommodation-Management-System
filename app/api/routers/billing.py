from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user, require_roles
from app.database.session import get_db
from app.models.resident import ResidentProfile
from app.models.user import User, UserRole
from app.schemas.billing import (
    BillingSummary,
    PaymentCreate,
    PaymentOut,
    PaymentPage,
    ResidentChargeCreate,
    ResidentChargeOut,
    ResidentChargePage,
    ResidentStatement,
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


@router.post("/rent-configurations", response_model=RentConfigurationOut, status_code=201)
def create_rent_configuration(
    data: RentConfigurationCreate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(admin),
):
    return run(service.create_rent_configuration, db, data.model_dump())


@router.get("/rent-configurations", response_model=RentConfigurationPage)
def get_rent_configurations(
    building_id: int | None = None,
    room_type: Literal["Single", "Double", "Triple", "Shared"] | None = None,
    active_on: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = Depends(get_db),
    _current_user: User = Depends(operators),
):
    return service.list_rent_configurations(
        db, page=page, page_size=page_size, building_id=building_id, room_type=room_type, active_on=active_on
    )


@router.put("/rent-configurations/{config_id}", response_model=RentConfigurationOut)
def put_rent_configuration(
    config_id: int,
    data: RentConfigurationUpdate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(admin),
):
    return run(service.update_rent_configuration, db, config_id, data.model_dump())


@router.post("/charges", response_model=ResidentChargeOut, status_code=201)
def create_charge(
    data: ResidentChargeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    return run(service.create_charge, db, data.model_dump(), current_user)


@router.get("/charges", response_model=ResidentChargePage)
def get_charges(
    resident_id: int | None = None,
    building_id: int | None = None,
    billing_month: Annotated[int | None, Query(ge=1, le=12)] = None,
    billing_year: Annotated[int | None, Query(ge=2000, le=9999)] = None,
    charge_type: Literal["Rent", "Electricity", "Water", "Maintenance", "Other"] | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    _check_period(billing_month, billing_year)
    resident_id = _accessible_resident_id(db, current_user, resident_id)
    return service.list_charges(
        db, page=page, page_size=page_size, resident_id=resident_id, billing_month=billing_month,
        billing_year=billing_year, building_id=building_id, charge_type=charge_type,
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
    return run(
        service.resident_statement, db, resident_id, billing_month=billing_month,
        billing_year=billing_year, page=page, page_size=page_size,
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
    return service.list_payments(
        db, page=page, page_size=page_size, resident_id=resident_id, status=status,
        payment_month=payment_month, payment_year=payment_year, building_id=building_id,
    )


@router.get("/summary", response_model=BillingSummary)
def get_summary(
    billing_month: Annotated[int | None, Query(ge=1, le=12)] = None,
    billing_year: Annotated[int | None, Query(ge=2000, le=9999)] = None,
    building_id: int | None = None,
    db: Session = Depends(get_db),
    _current_user: User = Depends(operators),
):
    _check_period(billing_month, billing_year)
    return service.billing_summary(db, billing_month=billing_month, billing_year=billing_year, building_id=building_id)
