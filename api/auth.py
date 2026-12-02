import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload
from starlette.requests import Request

from api.config import ACCESS_TOKEN_TTL
from api.database import get_db
from api.diagnostics import log_safe_exception
from api.models import Role, User
from api.security import (
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
from api.validation import email_field

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger("api.auth")


class LoginRequest(BaseModel):
    email: EmailStr = email_field()
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class UserCreate(BaseModel, extra="ignore"):
    email: EmailStr = email_field()
    password: str = Field(min_length=12, max_length=128)
    roles: list[Literal["admin", "analyst", "operator", "campaign_manager"]] = Field(
        min_length=1
    )


class UserResponse(BaseModel):
    id: int
    email: EmailStr = email_field()
    roles: list[str]


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    try:
        user = (
            db.query(User)
            .options(selectinload(User.roles))
            .filter(User.email == payload.email.lower())
            .first()
        )
    except SQLAlchemyError as error:
        log_safe_exception(logger, request=request, stage="user_lookup", error=error)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable",
        ) from None
    except Exception as error:
        log_safe_exception(logger, request=request, stage="user_lookup", error=error)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication failed",
        ) from None

    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        valid_credentials = verify_password(payload.password, user.password_hash)
    except Exception as error:
        log_safe_exception(
            logger, request=request, stage="password_verification", error=error
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication failed",
        ) from None

    if not valid_credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return TokenResponse(
            access_token=create_access_token(user),
            expires_in=int(ACCESS_TOKEN_TTL.total_seconds()),
        )
    except Exception as error:
        log_safe_exception(logger, request=request, stage="jwt_creation", error=error)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable",
        ) from None


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse(
        id=user.id, email=user.email, roles=sorted(role.name for role in user.roles)
    )


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> UserResponse:
    email = payload.email.lower()
    if db.query(User).filter(User.email == email).first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email already exists"
        )
    roles = db.query(Role).filter(Role.name.in_(set(payload.roles))).all()
    if {role.name for role in roles} != set(payload.roles):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unknown role"
        )
    user = User(email=email, password_hash=hash_password(payload.password), roles=roles)
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserResponse(
        id=user.id, email=user.email, roles=sorted(role.name for role in user.roles)
    )
