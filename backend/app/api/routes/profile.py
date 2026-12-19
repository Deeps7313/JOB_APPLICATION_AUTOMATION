"""Candidate profile and preference routes (handlers land in Phase 2).

Every handler resolves the candidate from the authenticated session. There is no
`candidate_id` parameter anywhere in this module by design.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes._stub import not_implemented

router = APIRouter(tags=["profile"])

_PHASE = "phase-2"


@router.get("/api/profile", status_code=501, summary="Read the candidate profile")
async def get_profile() -> None:
    """Return the authenticated candidate's profile. Phase 2."""
    not_implemented(_PHASE)


@router.put("/api/profile", status_code=501, summary="Update the candidate profile")
async def update_profile() -> None:
    """Replace mutable profile fields for the authenticated candidate. Phase 2."""
    not_implemented(_PHASE)


@router.get("/api/preferences", status_code=501, summary="Read job preferences")
async def get_preferences() -> None:
    """Return target roles, locations, work mode and salary preferences. Phase 2."""
    not_implemented(_PHASE)


@router.put("/api/preferences", status_code=501, summary="Update job preferences")
async def update_preferences() -> None:
    """Replace preferences for the authenticated candidate. Phase 2."""
    not_implemented(_PHASE)
