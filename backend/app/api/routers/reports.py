from calendar import monthrange
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.database.session import get_db
from app.models.user import User, UserRole
from app.schemas.reports import (
    FinancialReport,
    MaintenanceReport,
    OccupancyReport,
    ReportType,
    ResidentReport,
)
from app.services import billing, reports as service

router = APIRouter(prefix="/reports", tags=["reports and analytics"])
staff_access = require_roles(UserRole.ADMIN, UserRole.ACCOMMODATION_MANAGER)


def _date_range(start_date: date | None, end_date: date | None) -> tuple[date, date]:
    today = date.today()
    end = end_date or today
    if start_date is None:
        start = date(end.year - 1, end.month, min(end.day, monthrange(end.year - 1, end.month)[1]))
    else:
        start = start_date
    if start > end:
        raise HTTPException(status_code=422, detail="start_date cannot be later than end_date")
    if (end.year - start.year) * 12 + end.month - start.month + 1 > 36:
        raise HTTPException(status_code=422, detail="Report date range is limited to 36 months")
    return start, end


def _scope(db: Session, user: User, building_id: int | None) -> list[int] | None:
    scope = billing.assigned_building_ids(db, user)
    try:
        service._validate_building_scope(db, building_id, scope)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return scope


def _generate(
    report_type: str,
    db: Session,
    user: User,
    start_date: date | None,
    end_date: date | None,
    building_id: int | None,
    resident_status: str | None = None,
    allocation_status: str | None = None,
    charge_status: str | None = None,
    payment_status: str | None = None,
    maintenance_status: str | None = None,
) -> dict:
    start, end = _date_range(start_date, end_date)
    if report_type == "occupancy" and end > date.today():
        raise HTTPException(status_code=422, detail="Occupancy reports cannot include future dates")
    try:
        report = service.generate_report(
            db,
            report_type,
            start_date=start,
            end_date=end,
            building_id=building_id,
            allowed_building_ids=_scope(db, user, building_id),
            resident_status=resident_status,
            allocation_status=allocation_status,
            charge_status=charge_status,
            payment_status=payment_status,
            maintenance_status=maintenance_status,
        )
        report["filters"] = {
            "start_date": start,
            "end_date": end,
            "building_id": building_id,
            "resident_status": resident_status,
            "allocation_status": allocation_status,
            "charge_status": charge_status,
            "payment_status": payment_status,
            "maintenance_status": maintenance_status,
        }
        return report
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


def _filters(
    start_date: date | None,
    end_date: date | None,
    building_id: int | None,
    report_type: str,
    resident_status: str | None,
    allocation_status: str | None,
    charge_status: str | None,
    payment_status: str | None,
    maintenance_status: str | None,
) -> dict:
    return {
        "start_date": start_date,
        "end_date": end_date,
        "building_id": building_id,
        "resident_status": resident_status if report_type == "residents" else None,
        "allocation_status": allocation_status if report_type == "residents" else None,
        "charge_status": charge_status if report_type == "financial" else None,
        "payment_status": payment_status if report_type == "financial" else None,
        "maintenance_status": maintenance_status if report_type == "maintenance" else None,
    }


@router.get("/occupancy", response_model=OccupancyReport)
def get_occupancy_report(
    start_date: date | None = None,
    end_date: date | None = None,
    building_id: Annotated[int | None, Query(gt=0)] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(staff_access),
):
    return _generate("occupancy", db, current_user, start_date, end_date, building_id)


@router.get("/residents", response_model=ResidentReport)
def get_resident_report(
    start_date: date | None = None,
    end_date: date | None = None,
    building_id: Annotated[int | None, Query(gt=0)] = None,
    resident_status: str | None = Query(None, pattern="^(Active|Inactive|On Leave)$"),
    allocation_status: str | None = Query(None, pattern="^(Active|Completed|Cancelled)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(staff_access),
):
    return _generate(
        "residents", db, current_user, start_date, end_date, building_id,
        resident_status=resident_status, allocation_status=allocation_status,
    )


@router.get("/financial", response_model=FinancialReport)
def get_financial_report(
    start_date: date | None = None,
    end_date: date | None = None,
    building_id: Annotated[int | None, Query(gt=0)] = None,
    charge_status: str | None = Query(None, pattern="^(Pending|Partially Paid|Paid|Overdue)$"),
    payment_status: str | None = Query(None, pattern="^(Pending|Completed|Failed)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(staff_access),
):
    return _generate(
        "financial", db, current_user, start_date, end_date, building_id,
        charge_status=charge_status, payment_status=payment_status,
    )


@router.get("/maintenance", response_model=MaintenanceReport)
def get_maintenance_report(
    start_date: date | None = None,
    end_date: date | None = None,
    building_id: Annotated[int | None, Query(gt=0)] = None,
    status: str | None = Query(None, pattern="^(Open|Assigned|In Progress|Resolved|Closed)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(staff_access),
):
    return _generate(
        "maintenance", db, current_user, start_date, end_date, building_id,
        maintenance_status=status,
    )


@router.get("/{report_type}/export.xlsx")
def export_report(
    report_type: ReportType,
    start_date: date | None = None,
    end_date: date | None = None,
    building_id: Annotated[int | None, Query(gt=0)] = None,
    resident_status: str | None = Query(None, pattern="^(Active|Inactive|On Leave)$"),
    allocation_status: str | None = Query(None, pattern="^(Active|Completed|Cancelled)$"),
    charge_status: str | None = Query(None, pattern="^(Pending|Partially Paid|Paid|Overdue)$"),
    payment_status: str | None = Query(None, pattern="^(Pending|Completed|Failed)$"),
    maintenance_status: str | None = Query(None, pattern="^(Open|Assigned|In Progress|Resolved|Closed)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(staff_access),
):
    filters = _filters(
        start_date, end_date, building_id, report_type, resident_status,
        allocation_status, charge_status, payment_status, maintenance_status,
    )
    report = _generate(report_type, db, current_user, **filters)
    content = service.build_xlsx(service.report_sheets(report_type, report))
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{report_type}-report.xlsx"'},
    )
