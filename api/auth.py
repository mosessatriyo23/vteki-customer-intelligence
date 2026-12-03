import logging
import math
import threading
import time
from collections import deque
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload
from starlette.requests import Request

from api.audit import record_audit_event
from api.config import (
    ACCESS_TOKEN_TTL,
    LOGIN_RATE_LIMIT_LOCKOUT_SECONDS,
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS,
    LOGIN_RATE_LIMIT_WINDOW_SECONDS,
)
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


@lru_cache(maxsize=1)
def _get_dummy_password_hash() -> str:
    """Lazy constant-time fallback hash (bcrypt 12 rounds) so cold-start imports stay fast."""
    return hash_password("vteki-dummy-constant-time-secret-check")


class LoginRateLimiter:
    """Thread-safe sliding-window login limiter with temporary lockout only."""

    def __init__(
        self,
        *,
        max_attempts: int = LOGIN_RATE_LIMIT_MAX_ATTEMPTS,
        window_seconds: int = LOGIN_RATE_LIMIT_WINDOW_SECONDS,
        lockout_seconds: int = LOGIN_RATE_LIMIT_LOCKOUT_SECONDS,
        ip_multiplier: int = 4,
    ) -> None:
        self.max_attempts = max(1, max_attempts)
        self.window_seconds = max(1, window_seconds)
        self.lockout_seconds = max(1, lockout_seconds)
        self.ip_max_attempts = self.max_attempts * max(1, ip_multiplier)
        self._lock = threading.Lock()
        self._attempts: dict[str, deque[float]] = {}
        self._locked_until: dict[str, float] = {}

    def _prune(self, key: str, now: float) -> deque[float]:
        bucket = self._attempts.setdefault(key, deque())
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if not bucket:
            self._attempts.pop(key, None)
        return bucket

    def check_retry_after(
        self, *, client_ip: str, email: str, now: float | None = None
    ) -> int | None:
        ts = time.monotonic() if now is None else now
        keys = (f"pair:{client_ip}:{email}", f"ip:{client_ip}")
        with self._lock:
            max_retry = 0
            for key in keys:
                until = self._locked_until.get(key)
                if until is not None:
                    if ts < until:
                        max_retry = max(max_retry, max(1, math.ceil(until - ts)))
                    else:
                        self._locked_until.pop(key, None)
                        self._attempts.pop(key, None)
            return max_retry if max_retry > 0 else None

    def record_failure(
        self, *, client_ip: str, email: str, now: float | None = None
    ) -> None:
        ts = time.monotonic() if now is None else now
        checks = (
            (f"pair:{client_ip}:{email}", self.max_attempts),
            (f"ip:{client_ip}", self.ip_max_attempts),
        )
        with self._lock:
            for key, limit in checks:
                bucket = self._prune(key, ts)
                bucket.append(ts)
                self._attempts[key] = bucket
                if len(bucket) >= limit:
                    self._locked_until[key] = ts + self.lockout_seconds
                    bucket.clear()

    def record_success(self, *, client_ip: str, email: str) -> None:
        pair_key = f"pair:{client_ip}:{email}"
        with self._lock:
            self._attempts.pop(pair_key, None)
            self._locked_until.pop(pair_key, None)

    def reset(self) -> None:
        with self._lock:
            self._attempts.clear()
            self._locked_until.clear()


login_rate_limiter = LoginRateLimiter()


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first[:64]
    return request.client.host if request.client else "unknown"


class LoginRequest(BaseModel):
    email: EmailStr = email_field()
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: "UserResponse | None" = None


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


TokenResponse.model_rebuild()


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    normalized_email = payload.email.lower()
    client_ip = _client_ip(request)
    retry_after = login_rate_limiter.check_retry_after(
        client_ip=client_ip, email=normalized_email
    )
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    try:
        user = (
            db.query(User)
            .options(selectinload(User.roles))
            .filter(User.email == normalized_email)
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
        try:
            verify_password(payload.password, _get_dummy_password_hash())
        except Exception:
            pass
        login_rate_limiter.record_failure(client_ip=client_ip, email=normalized_email)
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
        login_rate_limiter.record_failure(client_ip=client_ip, email=normalized_email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    login_rate_limiter.record_success(client_ip=client_ip, email=normalized_email)

    try:
        return TokenResponse(
            access_token=create_access_token(user),
            expires_in=int(ACCESS_TOKEN_TTL.total_seconds()),
            user=UserResponse(
                id=user.id,
                email=user.email,
                roles=sorted(role.name for role in user.roles),
            ),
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
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_roles("admin")),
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
    db.flush()
    role_names = sorted(role.name for role in roles)
    record_audit_event(
        db,
        request_id=request.state.request_id,
        correlation_id=request.state.correlation_id,
        event_type="user.created",
        actor_id=actor.id,
        entity_type="user",
        entity_id=user.id,
        details={
            "target_user_id": user.id,
            "email": user.email,
            "roles": role_names,
            "is_active": user.is_active,
        },
    )
    db.commit()
    db.refresh(user)
    return UserResponse(id=user.id, email=user.email, roles=role_names)
