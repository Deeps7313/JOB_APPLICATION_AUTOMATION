from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from fastapi import Cookie, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.database.session import get_db  # type: ignore[import-not-found]
from app.security.auth_primitives import (
    generate_csrf_token,
    generate_opaque_token,
    hash_token,
    session_expiry,
    utc_now,
    verify_csrf_token,
)

SESSION_COOKIE_NAME = "jobapply_session"
CSRF_COOKIE_NAME = "jobapply_csrf"


@dataclass(frozen=True)
class AuthenticatedActor:
    user_id: UUID
    candidate_id: UUID
    email: str
    role: str
    session_id: UUID
    csrf_token: str


def set_auth_cookies(
    response: Response,
    *,
    raw_session_token: str,
    csrf_token: str,
    secure_cookies: bool = True,
    max_age_seconds: int = 86400,
) -> None:
    """Attach HttpOnly session cookie and readable CSRF cookie."""
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_session_token,
        httponly=True,
        secure=secure_cookies,
        samesite="lax",
        max_age=max_age_seconds,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=secure_cookies,
        samesite="lax",
        max_age=max_age_seconds,
        path="/",
    )


def clear_auth_cookies(response: Response, *, secure_cookies: bool = True) -> None:
    response.delete_cookie(SESSION_COOKIE_NAME, path="/", secure=secure_cookies, samesite="lax")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/", secure=secure_cookies, samesite="lax")


def issue_session_record(db: Session, *, user: Any) -> tuple[str, str, Any]:
    """Create a hashed server-side session record in PostgreSQL."""
    from app.models.user_session import UserSession  # type: ignore[import-not-found]

    raw_token = generate_opaque_token()
    csrf_token = generate_csrf_token()
    record = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        csrf_token=csrf_token,
        expires_at=session_expiry(24),
        revoked_at=None,
    )
    db.add(record)
    db.flush()
    return raw_token, csrf_token, record


def get_current_actor(
    request: Request,
    db: Session = Depends(get_db),
    raw_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    csrf_cookie: str | None = Cookie(default=None, alias=CSRF_COOKIE_NAME),
    x_csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> AuthenticatedActor:
    """Validate session cookie, revocation state, expiry, and CSRF on unsafe methods."""
    if not raw_session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    from app.models.user_session import UserSession  # type: ignore[import-not-found]

    token_digest = hash_token(raw_session)
    session = (
        db.query(UserSession)
        .filter(UserSession.token_hash == token_digest)
        .first()
    )
    now = utc_now()
    if (
        session is None
        or session.revoked_at is not None
        or session.expires_at <= now
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")

    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        # Require header token to match both the session's CSRF token and cookie.
        if not verify_csrf_token(session.csrf_token, x_csrf_token) or not verify_csrf_token(
            csrf_cookie, x_csrf_token
        ):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF validation failed")

    user = session.user
    if user is None or not getattr(user, "is_active", True):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account inactive")

    candidate_id = getattr(user, "candidate_profile", None).id if getattr(user, "candidate_profile", None) else user.id
    return AuthenticatedActor(
        user_id=user.id,
        candidate_id=candidate_id,
        email=user.email,
        role=getattr(user, "role", "candidate"),
        session_id=session.id,
        csrf_token=session.csrf_token,
    )


def assert_candidate_ownership(actor: AuthenticatedActor, target_candidate_id: UUID) -> None:
    """Enforce strict resource ownership across candidate-scoped records."""
    if actor.role != "admin" and actor.candidate_id != target_candidate_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
