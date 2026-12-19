"""Resume routes (contract fixed in Phase 1, handlers land in Phase 3).

Ownership rule: an authenticated candidate may only read, process or delete
resumes they own. A resume owned by another candidate answers 404, not 403, so
the API does not confirm that the identifier exists.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.params import OpaqueId
from app.api.routes._stub import not_implemented

router = APIRouter(tags=["resumes"])

_PHASE = "phase-3"


@router.post("/api/resumes/upload", status_code=501, summary="Upload a resume")
async def upload_resume() -> None:
    """Accept a PDF or DOCX upload after signature, size and malware checks. Phase 3."""
    not_implemented(_PHASE)


@router.get("/api/resumes", status_code=501, summary="List the candidate's resumes")
async def list_resumes() -> None:
    """Return resume versions owned by the authenticated candidate. Phase 3."""
    not_implemented(_PHASE)


@router.post("/api/resumes/{id}/process", status_code=501, summary="Process a resume")
async def process_resume(id: OpaqueId) -> None:
    """Extract text and structured facts from a resume version. Phase 3."""
    not_implemented(_PHASE)


@router.get("/api/resumes/{id}/profile", status_code=501, summary="Read extracted facts")
async def get_resume_profile(id: OpaqueId) -> None:
    """Return the extracted, candidate-corrected facts for a resume version. Phase 3."""
    not_implemented(_PHASE)


@router.get("/api/resumes/{id}", status_code=501, summary="Read resume metadata")
async def get_resume(id: OpaqueId) -> None:
    """Return metadata for one resume version. Phase 3."""
    not_implemented(_PHASE)


@router.delete("/api/resumes/{id}", status_code=501, summary="Delete a resume version")
async def delete_resume(id: OpaqueId) -> None:
    """Soft-delete a resume version and synchronise its vector records. Phase 3."""
    not_implemented(_PHASE)
