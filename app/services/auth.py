from functools import lru_cache

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models.user import User, UserRole
from app.repositories.users import get_user_by_email


class DuplicateEmailError(ValueError):
    """Raised when an account already exists for an email address."""


class InvalidCredentialsError(ValueError):
    """Raised when an email/password pair is invalid."""


class InactiveAccountError(ValueError):
    """Raised when an account is disabled."""


@lru_cache(maxsize=1)
def _dummy_password_hash() -> str:
    return hash_password("unusable-dummy-password-for-timing-equalization")


def register_resident(
    database: Session,
    *,
    full_name: str,
    email: str,
    mobile_number: str,
    password: str,
) -> User:
    if get_user_by_email(database, email) is not None:
        raise DuplicateEmailError

    user = User(
        full_name=full_name,
        email=email,
        mobile_number=mobile_number,
        hashed_password=hash_password(password),
        role=UserRole.RESIDENT,
        is_active=True,
    )
    database.add(user)
    try:
        database.commit()
    except IntegrityError as error:
        database.rollback()
        raise DuplicateEmailError from error
    database.refresh(user)
    return user


def authenticate_user(database: Session, *, email: str, password: str) -> User:
    user = get_user_by_email(database, email)
    password_hash = user.hashed_password if user is not None else _dummy_password_hash()
    password_matches = verify_password(password, password_hash)
    if user is None or not password_matches:
        raise InvalidCredentialsError
    if not user.is_active:
        raise InactiveAccountError
    return user
