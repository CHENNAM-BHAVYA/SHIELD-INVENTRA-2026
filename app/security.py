"""Reusable password hashing and signed access-token helpers."""

from datetime import datetime, timedelta, timezone
import secrets
from typing import Any

from jose import JWTError, jwt
from pwdlib import PasswordHash

from app.config import Settings


_password_hash = PasswordHash.recommended()
_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters.")
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _password_hash.verify(password, password_hash)


def create_access_token(
    subject: str,
    settings: Settings,
    *,
    role: str = "user",
    token_version: int = 0,
) -> str:
    now = datetime.now(timezone.utc)
    claims: dict[str, Any] = {
        "sub": subject,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
        "iss": "shield",
        "aud": "shield-api",
        "jti": secrets.token_urlsafe(16),
        "role": role,
        "tv": token_version,
    }
    return jwt.encode(claims, settings.secret_key, algorithm=_ALGORITHM)


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    try:
        return jwt.decode(
            token,
            settings.secret_key,
            algorithms=[_ALGORITHM],
            issuer="shield",
            audience="shield-api",
        )
    except JWTError as exc:
        raise ValueError("Invalid or expired access token.") from exc
