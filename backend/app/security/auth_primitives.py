from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

_password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,  # 64 MiB
    parallelism=4,
    hash_len=32,
    salt_len=16,
)


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp for consistent DB persistence."""
    return datetime.now(UTC)


def hash_password(plain_password: str) -> str:
    """Hash a user password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a password against an Argon2id hash without leaking timing signals."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def generate_opaque_token() -> str:
    """Generate a high-entropy URL-safe session identifier."""
    return secrets.token_urlsafe(32)


def hash_token(raw_token: str) -> str:
    """Store only a SHA-256 digest of session tokens in PostgreSQL."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    """Generate a per-session CSRF token paired with cookie auth."""
    return secrets.token_urlsafe(24)


def verify_csrf_token(expected: str | None, provided: str | None) -> bool:
    """Constant-time comparison for double-submit / header CSRF validation."""
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))


def session_expiry(ttl_hours: int = 24) -> datetime:
    """Compute UTC expiration timestamp for a new session."""
    return utc_now() + timedelta(hours=ttl_hours)
