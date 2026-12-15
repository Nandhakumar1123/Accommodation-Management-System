from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.search import NaturalLanguageSearchRequest, NaturalLanguageSearchResponse
from app.services import natural_language_search as service

router = APIRouter(prefix="/search", tags=["search"])


@router.post(
    "/natural-language",
    response_model=NaturalLanguageSearchResponse,
)
def post_natural_language_search(
    data: NaturalLanguageSearchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    try:
        return service.search_natural_language(db, data, current_user)
    except service.NaturalLanguageSearchError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from error
