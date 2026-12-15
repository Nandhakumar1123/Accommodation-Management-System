from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user, require_roles
from app.database.session import get_db
from app.models.user import User, UserRole
from app.schemas.audit import AuditLogPage
from app.services.audit import list_logs

router = APIRouter(prefix="/audit-logs", tags=["audit-logs"])
authorized = require_roles(UserRole.ADMIN, UserRole.ACCOMMODATION_MANAGER)


@router.get("", response_model=AuditLogPage)
def get_audit_logs(date_from: date | None = None, date_to: date | None = None,
                   actor_id: int | None = Query(None, ge=1), action: str | None = Query(None, max_length=60),
                   entity_type: str | None = Query(None, max_length=60),
                   page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
                   db: Session = Depends(get_db), user: User = Depends(authorized)):
    return list_logs(db, user, page=page, page_size=page_size, date_from=date_from,
                     date_to=date_to, actor_id=actor_id, action=action, entity_type=entity_type)
