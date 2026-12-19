"""Administrative control routes (contract fixed in Phase 1, handlers in Phase 12).

These are not candidate actions. Each requires an administrative role that a
normal session cannot acquire, and the kill-switch behaviour they expose is
enforced inside the backend and worker processes - never by a frontend flag.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes._stub import not_implemented

router = APIRouter(tags=["admin"])

_PHASE = "phase-12"


@router.post("/api/admin/workers/pause", status_code=501, summary="Pause background workers")
async def pause_workers() -> None:
    """Stop background discovery and preparation. Admin role required. Phase 12."""
    not_implemented(_PHASE)


@router.post("/api/admin/workers/resume", status_code=501, summary="Resume background workers")
async def resume_workers() -> None:
    """Resume background work after a pause. Admin role required. Phase 12."""
    not_implemented(_PHASE)


@router.post(
    "/api/admin/automation/disable", status_code=501, summary="Disable browser automation"
)
async def disable_automation() -> None:
    """Block new submission attempts at the backend guard. Admin role required. Phase 12."""
    not_implemented(_PHASE)
