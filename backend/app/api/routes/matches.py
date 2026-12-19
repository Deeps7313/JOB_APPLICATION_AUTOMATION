"""Eligibility and match routes (contract fixed in Phase 1, handlers in Phase 5).

Eligibility is a rule-based decision and matching is a ranking problem. They are
separate resources here so the UI can show a rule outcome and a score without
blending them into one opaque number.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.params import OpaqueId
from app.api.routes._stub import not_implemented

router = APIRouter(tags=["matches"])

_PHASE = "phase-5"


@router.get("/api/matches", status_code=501, summary="List match results")
async def list_matches() -> None:
    """Return eligibility results and component scores for the candidate. Phase 5."""
    not_implemented(_PHASE)


@router.get("/api/matches/{id}", status_code=501, summary="Read one match result")
async def get_match(id: OpaqueId) -> None:
    """Return the eligibility verdict and explainable score breakdown. Phase 5."""
    not_implemented(_PHASE)
