from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

PASSWORD_HASHER = PasswordHash.recommended()
JWT_ALGORITHM = "HS256"
JWT_ISSUER = "accommodation-management-system"


class AuthConfigurationError(RuntimeError):
    """Raised when JWT signing is not securely configured."""


class TokenValidationError(ValueError):
    """Raised when a JWT is invalid or expired."""


def get_jwt_secret() -> str:
    configured_secret = settings.jwt_secret_key
    if configured_secret is None:
        raise AuthConfigurationError("JWT_SECRET_KEY is not configured")

    secret = configured_secret.get_secret_value()
    if len(secret.encode("utf-8")) < 32:
        raise AuthConfigurationError("JWT_SECRET_KEY must contain at least 32 bytes")
    return secret


def hash_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return PASSWORD_HASHER.verify(password, password_hash)


def create_access_token(subject: int) -> str:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.jwt_access_token_expire_minutes)
    payload = {
        "sub": str(subject),
        "iat": now,
        "exp": expires_at,
        "iss": JWT_ISSUER,
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, object]:
    try:
        payload = jwt.decode(
            token,
            get_jwt_secret(),
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            options={"require": ["exp", "iat", "iss", "sub"]},
        )
    except AuthConfigurationError:
        raise
    except jwt.PyJWTError as error:
        raise TokenValidationError("Invalid access token") from error

    if not isinstance(payload.get("sub"), str):
        raise TokenValidationError("Invalid access token")
    return payload
