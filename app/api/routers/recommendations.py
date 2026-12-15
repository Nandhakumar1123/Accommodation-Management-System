from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user, require_roles
from app.database.session import get_db
from app.models.resident import ResidentProfile
from app.models.user import User, UserRole
from app.schemas.recommendation import (
    BedRecommendationRequest,
    BedRecommendationResponse,
    RecommendationResidentOut,
)
from app.services import recommendations as service

router = APIRouter(prefix="/recommendations", tags=["recommendations"])
operators = require_roles(UserRole.ADMIN, UserRole.ACCOMMODATION_MANAGER)


def run(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except service.RecommendationError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from error


def _authorize_request(
    db: Session,
    user: User,
    resident_id: int,
    preferred_building_id: int | None,
) -> list[int] | None:
    resident = db.get(ResidentProfile, resident_id)
    if resident is None:
        raise HTTPException(status_code=404, detail="Resident profile not found")

    if user.role == UserRole.RESIDENT:
        if resident.user_id != user.id:
            raise HTTPException(status_code=404, detail="Resident profile not found")
        return None

    if user.role == UserRole.ACCOMMODATION_MANAGER:
        building_ids = service.assigned_building_ids(db, user.id)
        if preferred_building_id is not None and preferred_building_id not in building_ids:
            raise HTTPException(status_code=404, detail="Building not found")
        if (
            preferred_building_id is None
            and not service.resident_has_assigned_building(db, resident_id, building_ids)
        ):
            raise HTTPException(status_code=404, detail="Resident profile not found")
        return building_ids

    return None


@router.get("/residents", response_model=list[RecommendationResidentOut])
def get_recommendation_residents(
    building_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(operators),
):
    allowed_building_ids = None
    if current_user.role == UserRole.ACCOMMODATION_MANAGER:
        allowed_building_ids = service.assigned_building_ids(db, current_user.id)
        if building_id is not None and building_id not in allowed_building_ids:
            raise HTTPException(status_code=404, detail="Building not found")
    return service.list_recommendation_residents(
        db,
        allowed_building_ids=allowed_building_ids,
        building_id=building_id,
    )


@router.post("/beds", response_model=BedRecommendationResponse)
def post_bed_recommendations(
    data: BedRecommendationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    allowed_building_ids = _authorize_request(
        db, current_user, data.resident_id, data.preferred_building_id
    )
    return run(
        service.recommend_beds,
        db,
        resident_id=data.resident_id,
        preferences=data.model_dump(exclude={"resident_id"}),
        allowed_building_ids=allowed_building_ids,
    )


@router.get("/beds/{resident_id}", response_model=BedRecommendationResponse)
def get_bed_recommendations(
    resident_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    allowed_building_ids = _authorize_request(db, current_user, resident_id, None)
    return run(
        service.recommend_beds,
        db,
        resident_id=resident_id,
        allowed_building_ids=allowed_building_ids,
    )
