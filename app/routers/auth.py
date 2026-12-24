from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import math

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import get_db
from app.dependencies import get_settings, require_active_user
from app.models import AuditLog, LoginAttemptBucket, User
from app.schemas import (
    LoginRequest,
    LoginResponse,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    UserResponse,
)
from app.security import create_access_token, hash_password, verify_password


router = APIRouter(prefix="/api", tags=["authentication"])

LOGIN_WINDOW = timedelta(minutes=15)
LOGIN_BLOCK_DURATION = timedelta(minutes=15)
ACCOUNT_FAILURE_LIMIT = 5
SOURCE_FAILURE_LIMIT = 30


def audit(session: Session, action: str, actor_id: int | None = None, target_id: str | None = None, metadata: str | None = None) -> None:
    session.add(AuditLog(user_id=actor_id, action=action, resource_type="user", resource_id=target_id))


def _login_bucket_keys(settings: Settings, email: str, source: str) -> dict[str, int]:
    secret = settings.secret_key.encode("utf-8")
    values = (
        (f"account:{email}", ACCOUNT_FAILURE_LIMIT),
        (f"source:{source}", SOURCE_FAILURE_LIMIT),
    )
    return {
        hmac.new(secret, value.encode("utf-8"), hashlib.sha256).hexdigest(): limit
        for value, limit in values
    }


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _is_login_blocked(
    session: Session, bucket_limits: dict[str, int], now: datetime
) -> int | None:
    buckets = session.scalars(
        select(LoginAttemptBucket).where(
            LoginAttemptBucket.bucket_key.in_(bucket_limits)
        )
    ).all()
    retry_after = [
        max(1, math.ceil((_utc(bucket.blocked_until) - now).total_seconds()))
        for bucket in buckets
        if bucket.blocked_until is not None and _utc(bucket.blocked_until) > now
    ]
    return max(retry_after) if retry_after else None


def _record_failed_login(
    session: Session, bucket_limits: dict[str, int], now: datetime
) -> None:
    cutoff = now - (LOGIN_WINDOW * 2)
    session.execute(
        delete(LoginAttemptBucket).where(
            LoginAttemptBucket.window_started_at < cutoff
        )
    )
    for key, limit in bucket_limits.items():
        bucket = session.get(LoginAttemptBucket, key)
        if bucket is None:
            bucket = LoginAttemptBucket(
                bucket_key=key,
                failure_count=0,
                window_started_at=now,
            )
            session.add(bucket)
        else:
            window_started_at = _utc(bucket.window_started_at)
            lock_expired = (
                bucket.blocked_until is not None
                and _utc(bucket.blocked_until) <= now
            )
            if now - window_started_at >= LOGIN_WINDOW or lock_expired:
                bucket.failure_count = 0
                bucket.window_started_at = now
                bucket.blocked_until = None
        bucket.failure_count += 1
        if bucket.failure_count >= limit:
            bucket.blocked_until = now + LOGIN_BLOCK_DURATION


def _begin_login_transaction(session: Session) -> None:
    if session.get_bind().dialect.name == "sqlite":
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")


@router.post("/auth/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, session: Session = Depends(get_db)) -> User:
    email = str(payload.email).strip().lower()
    existing = session.scalar(select(User).where(User.email == email))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with that email already exists.")
    try:
        password_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=password_hash,
        role="user",
        is_active=True,
        token_version=0,
    )
    session.add(user)
    try:
        session.flush()
        audit(session, "registration", actor_id=user.id, target_id=str(user.id))
        session.commit()
        session.refresh(user)
        return user
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with that email already exists.")


@router.post("/auth/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    request: Request,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LoginResponse:
    email = str(payload.email).strip().lower()
    source = request.client.host if request.client is not None else "unknown"
    bucket_limits = _login_bucket_keys(settings, email, source)
    now = datetime.now(timezone.utc)
    _begin_login_transaction(session)
    retry_after = _is_login_blocked(session, bucket_limits, now)
    if retry_after is not None:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many sign-in attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    user = session.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(payload.password, user.password_hash):
        audit(
            session,
            "failed_login",
            actor_id=user.id if user is not None else None,
            target_id=str(user.id) if user is not None else None,
        )
        _record_failed_login(session, bucket_limits, now)
        session.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password.")
    if not user.is_active:
        audit(session, "failed_login_inactive", actor_id=user.id, target_id=str(user.id))
        _record_failed_login(session, bucket_limits, now)
        session.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive.")

    user.last_login_at = datetime.now(timezone.utc)
    account_key = next(
        key
        for key, limit in bucket_limits.items()
        if limit == ACCOUNT_FAILURE_LIMIT
    )
    account_bucket = session.get(LoginAttemptBucket, account_key)
    if account_bucket is not None:
        session.delete(account_bucket)
    audit(session, "successful_login", actor_id=user.id, target_id=str(user.id))
    token = create_access_token(
        str(user.id), settings, role=user.role, token_version=user.token_version
    )
    session.commit()
    session.refresh(user)
    return LoginResponse(
        access_token=token,
        expires_in=settings.access_token_expire_minutes * 60,
        user=user,
    )


@router.post("/auth/logout")
def logout(user: User = Depends(require_active_user), session: Session = Depends(get_db)) -> dict[str, str]:
    user.token_version += 1
    audit(session, "logout", actor_id=user.id, target_id=str(user.id))
    session.commit()
    return {"detail": "Logged out."}


@router.get("/users/me", response_model=UserResponse)
def get_profile(user: User = Depends(require_active_user)) -> User:
    return user


@router.patch("/users/me", response_model=UserResponse)
def update_profile(payload: ProfileUpdateRequest, user: User = Depends(require_active_user), session: Session = Depends(get_db)) -> User:
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    session.commit()
    session.refresh(user)
    return user


@router.post("/users/change-password")
def change_password(payload: PasswordChangeRequest, user: User = Depends(require_active_user), session: Session = Depends(get_db)) -> dict[str, str]:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")
    if verify_password(payload.new_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="New password must differ from the current password.")
    try:
        user.password_hash = hash_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    user.token_version += 1
    audit(session, "password_change", actor_id=user.id, target_id=str(user.id))
    session.commit()
    return {"detail": "Password changed. Existing sessions are invalidated."}
