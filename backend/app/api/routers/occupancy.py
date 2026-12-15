from calendar import monthrange
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.database.session import get_db
from app.models.user import User, UserRole
from app.schemas.occupancy import OccupancyForecast, OccupancySummary
from app.services import occupancy as service
from app.services.billing import assigned_building_ids

router = APIRouter(prefix="/occupancy", tags=["occupancy forecasting"])
staff_access = require_roles(UserRole.ADMIN, UserRole.ACCOMMODATION_MANAGER)


def _month_distance(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month + 1


def _months_before(day: date, months: int) -> date:
    month_index = day.year * 12 + day.month - 1 - months
    return date(month_index // 12, month_index % 12 + 1, 1)


@router.get("/summary", response_model=OccupancySummary)
def occupancy_summary(
    db: Session = Depends(get_db),
    _current_user: User = Depends(staff_access),
):
    scope = assigned_building_ids(db, _current_user)
    return service.get_occupancy_summary(db, building_ids=scope)


@router.get("/forecast", response_model=OccupancyForecast)
def occupancy_forecast(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    db: Session = Depends(get_db),
    _current_user: User = Depends(staff_access),
):
    today = date.today()
    end = date_to or today
    start = date_from or _months_before(end, 11)
    if start > end:
        raise HTTPException(status_code=422, detail="date_from cannot be later than date_to")
    if end > today:
        raise HTTPException(status_code=422, detail="Historical date range cannot include future dates")
    if _month_distance(start, end) > 36:
        raise HTTPException(status_code=422, detail="Occupancy history is limited to 36 months")
    try:
        scope = assigned_building_ids(db, _current_user)
        return service.get_occupancy_forecast(db, date_from=start, date_to=end, building_ids=scope)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
