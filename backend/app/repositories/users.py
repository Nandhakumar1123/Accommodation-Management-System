from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User


def get_user_by_email(database: Session, email: str) -> User | None:
    return database.scalar(select(User).where(User.email == email))


def get_user_by_id(database: Session, user_id: int) -> User | None:
    return database.get(User, user_id)