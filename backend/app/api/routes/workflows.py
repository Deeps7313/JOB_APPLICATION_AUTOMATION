"""Workflow and scheduler status routes (contract fixed in Phase 1, handlers later).

Workflow state is read-only from the API: the orchestration graph writes it.
These routes never accept a candidate identifier; the session decides whose
workflow runs may be listed.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.params import OpaqueId
from app.api.routes._stub import not_implemented

router = APIRouter(tags=["workflows"])

_WORKFLOW_PHASE = "phase-9"
_SCHEDULER_PHASE = "phase-12"


@router.get("/api/workflows", status_code=501, summary="List workflow runs")
async def list_workflows() -> None:
    """Return LangGraph workflow runs owned by the authenticated candidate. Phase 9."""
    not_implemented(_WORKFLOW_PHASE)


@router.get("/api/workflows/{id}", status_code=501, summary="Read one workflow run")
async def get_workflow(id: OpaqueId) -> None:
    """Return current node, status and checkpoint reference. Phase 9."""
    not_implemented(_WORKFLOW_PHASE)


@router.get("/api/scheduler/status", status_code=501, summary="Read scheduler status")
async def scheduler_status() -> None:
    """Return background scheduler health for the authenticated candidate. Phase 12."""
    not_implemented(_SCHEDULER_PHASE)
