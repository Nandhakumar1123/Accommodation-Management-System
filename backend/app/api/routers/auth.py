from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_active_user
from app.core.security import AuthConfigurationError, create_access_token, verify_password, hash_password
from app.database.session import get_db
from app.models.user import User
from app.schemas.auth import (
    AuthTokenResponse,
    LoginRequest,
    MessageResponse,
    PasswordChangeRequest,
    RegisterRequest,
    UserPublic,
)
from app.services.auth import (
    DuplicateEmailError,
    InactiveAccountError,
    InvalidCredentialsError,
    authenticate_user,
    register_resident,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post(
    "/register",
    response_model=UserPublic,
    status_code=status.HTTP_201_CREATED,
)
def register(
    request: RegisterRequest,
    database: Session = Depends(get_db),
) -> User:
    try:
        return register_resident(
            database,
            full_name=request.full_name,
            email=str(request.email),
            mobile_number=request.mobile_number,
            password=request.password,
        )
    except DuplicateEmailError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        ) from error


@router.post("/login", response_model=AuthTokenResponse)
def login(
    request: LoginRequest,
    database: Session = Depends(get_db),
) -> AuthTokenResponse:
    try:
        user = authenticate_user(
            database,
            email=str(request.email),
            password=request.password,
        )
        token = create_access_token(user.id)
    except InvalidCredentialsError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    except InactiveAccountError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        ) from error
    except AuthConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable",
        ) from error
    return AuthTokenResponse(access_token=token, user=user)


@router.get("/me", response_model=UserPublic)
def get_me(current_user: User = Depends(get_current_active_user)) -> User:
    return current_user


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    request: PasswordChangeRequest,
    current_user: User = Depends(get_current_active_user),
    database: Session = Depends(get_db),
) -> MessageResponse:
    if not verify_password(request.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )
    current_user.hashed_password = hash_password(request.new_password)
    database.add(current_user)
    database.commit()
    return MessageResponse(message="Password changed successfully")
