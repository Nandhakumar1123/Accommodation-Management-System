from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import DatabaseConfigurationError
from app.database.session import check_database_connection
from app.schemas.health import DatabaseHealthResponse, HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/health/database", response_model=DatabaseHealthResponse)
def get_database_health() -> DatabaseHealthResponse:
    try:
        check_database_connection()
    except (DatabaseConfigurationError, SQLAlchemyError) as error:
        raise HTTPException(
            status_code=503,
            detail="Database connection unavailable",
        ) from error
    return DatabaseHealthResponse(status="ok")