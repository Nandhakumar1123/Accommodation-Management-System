from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.user import User, UserRole
from app.repositories.users import get_user_by_email
from app.schemas.auth import RegisterRequest

_ADMIN_BOOTSTRAP_LOCK_KEY = 0x4E45435441524144


class AdminAlreadyProvisionedError(ValueError):
    """Raised when an Admin account already exists."""


class AdminBootstrapEmailInUseError(ValueError):
    """Raised when the requested email belongs to an existing account."""


def provision_first_admin(
    database: Session,
    *,
    full_name: str,
    email: str,
    password: str,
) -> User:
    request = RegisterRequest.model_validate(
        {"full_name": full_name, "email": email, "password": password}
    )

    try:
        if database.get_bind().dialect.name == "postgresql":
            database.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key)"),
                {"lock_key": _ADMIN_BOOTSTRAP_LOCK_KEY},
            )
        elif database.get_bind().dialect.name != "sqlite":
            raise RuntimeError("Admin bootstrap requires PostgreSQL")

        existing_admin = database.scalar(
            select(User.id).where(User.role == UserRole.ADMIN).limit(1)
        )
        if existing_admin is not None:
            raise AdminAlreadyProvisionedError
        if get_user_by_email(database, str(request.email)) is not None:
            raise AdminBootstrapEmailInUseError

        user = User(
            full_name=request.full_name,
            email=str(request.email),
            hashed_password=hash_password(request.password),
            role=UserRole.ADMIN,
            is_active=True,
        )
        database.add(user)
        database.commit()
    except AdminAlreadyProvisionedError:
        database.rollback()
        raise
    except AdminBootstrapEmailInUseError:
        database.rollback()
        raise
    except IntegrityError as error:
        database.rollback()
        raise AdminBootstrapEmailInUseError from error
    except Exception:
        database.rollback()
        raise

    database.refresh(user)
    return user
