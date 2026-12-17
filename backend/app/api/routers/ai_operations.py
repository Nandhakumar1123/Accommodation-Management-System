from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.ai_operations import AiOperationRequest, AiOperationResponse
from app.services import ai_operations as service

router = APIRouter(prefix="/ai-operations", tags=["ai-operations"])


@router.post("/execute", response_model=AiOperationResponse)
def execute_ai_operation(
    data: AiOperationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    try:
        return service.execute_command(
            db,
            data.query,
            current_user,
            confirmed=data.confirmed,
            page=data.page,
            page_size=data.page_size,
        )
    except service.AiOperationError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from error
