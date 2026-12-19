"""Authentication routes (contract fixed in Phase 1, handlers land in Phase 2).

Binding convention: no route in this module accepts a user or candidate
identifier from the request. Identity is established server-side by the session
layer and read from the authenticated session, never from a payload.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes._stub import not_implemented

router = APIRouter(tags=["auth"])

_PHASE = "phase-2"


@router.post("/api/auth/register", status_code=501, summary="Create an account")
async def register() -> None:
    """Register a candidate account. Password hashing (Argon2id) lands in Phase 2."""
    not_implemented(_PHASE)


@router.post("/api/auth/login", status_code=501, summary="Start an authenticated session")
async def login() -> None:
    """Authenticate and issue a session cookie. Phase 2."""
    not_implemented(_PHASE)


@router.post("/api/auth/logout", status_code=501, summary="End the current session")
async def logout() -> None:
    """Revoke the server-side session. Phase 2."""
    not_implemented(_PHASE)
