"""Job discovery and import routes (contract fixed in Phase 1, handlers in Phase 4).

Only permitted sources are accepted: public board APIs and feeds, supported ATS
endpoints, and user-provided links or pasted descriptions. No route bypasses a
CAPTCHA, login wall or other access control on a source site.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.params import OpaqueId
from app.api.routes._stub import not_implemented

router = APIRouter(tags=["jobs"])

_PHASE = "phase-4"


@router.post("/api/jobs/import", status_code=501, summary="Import a job from a link or text")
async def import_job() -> None:
    """Accept a user-provided job URL or pasted description. Phase 4."""
    not_implemented(_PHASE)


@router.post("/api/jobs/discover", status_code=501, summary="Run permitted discovery")
async def discover_jobs() -> None:
    """Trigger permitted discovery across configured connectors. Phase 4."""
    not_implemented(_PHASE)


@router.get("/api/jobs", status_code=501, summary="List jobs")
async def list_jobs() -> None:
    """Return normalised, deduplicated job records. Phase 4."""
    not_implemented(_PHASE)


@router.get("/api/jobs/{id}", status_code=501, summary="Read one job")
async def get_job(id: OpaqueId) -> None:
    """Return one job record with its original title and description preserved. Phase 4."""
    not_implemented(_PHASE)
