"""Application lifecycle routes (contract fixed in Phase 1, handlers in Phases 8-11).

The submission route is the one place in the API surface that touches the
authoritative submission guard, and it does so deliberately in Phase 1: the
route text in `docs/api_contract.md` states that `POST /api/applications/{id}/submit`
must never mean "the frontend says this is approved, so submit it".

So the handler does not trust any client-supplied state. It builds the guard
context itself and lets the guard decide. Until Phases 2 and 10 can resolve a
session identity and an approval record, every field that would normally come
from persistence is supplied explicitly as `None`/`False`, which makes the
context fail closed. The resulting denial is the correct Phase 1 behaviour and is
also the invariant we want to keep: a missing fact denies, it never allows.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.params import IdempotencyKey, OpaqueId
from app.api.routes._stub import not_implemented
from app.core.config import get_settings
from app.core.exceptions import GuardDeniedError
from app.security.automation_security.submission_guard import (
    SubmissionGuardContext,
    evaluate_submission_guard,
)

router = APIRouter(tags=["applications"])

_PREPARE_PHASE = "phase-8"
_APPROVAL_PHASE = "phase-10"


@router.post("/api/applications/prepare", status_code=501, summary="Prepare an application")
async def prepare_application() -> None:
    """Generate and validate a draft for a matched job. Phase 8."""
    not_implemented(_PREPARE_PHASE)


@router.get("/api/applications", status_code=501, summary="List applications")
async def list_applications() -> None:
    """Return applications owned by the authenticated candidate. Phase 8."""
    not_implemented(_PREPARE_PHASE)


@router.get("/api/applications/{id}", status_code=501, summary="Read one application")
async def get_application(id: OpaqueId) -> None:
    """Return one application owned by the authenticated candidate. Phase 8."""
    not_implemented(_PREPARE_PHASE)


@router.put("/api/applications/{id}", status_code=501, summary="Edit an application draft")
async def update_application(id: OpaqueId) -> None:
    """Accept candidate edits and invalidate any prior approval hash. Phase 8."""
    not_implemented(_PREPARE_PHASE)


@router.post("/api/applications/{id}/approve", status_code=501, summary="Approve exact content")
async def approve_application(id: OpaqueId) -> None:
    """Record a hash-bound approval against the exact reviewed content. Phase 10."""
    not_implemented(_APPROVAL_PHASE)


@router.post("/api/applications/{id}/reject", status_code=501, summary="Reject a draft")
async def reject_application(id: OpaqueId) -> None:
    """Close the draft without submission. Phase 10."""
    not_implemented(_APPROVAL_PHASE)


@router.post("/api/applications/{id}/revoke-approval", status_code=501, summary="Revoke approval")
async def revoke_approval(id: OpaqueId) -> None:
    """Revoke an existing approval so it can no longer authorise submission. Phase 10."""
    not_implemented(_APPROVAL_PHASE)


@router.post(
    "/api/applications/{id}/submit",
    status_code=403,
    summary="Authorise a submission attempt",
)
async def submit_application(id: OpaqueId, idempotency_key: IdempotencyKey = None) -> None:
    """Evaluate the submission guard for the authenticated session.

    Phase 1 cannot resolve an identity (Phase 2) or an approval record
    (Phase 10), so the context is explicitly incomplete and the guard denies.
    The response lists the failed check names in `details`, which is what the
    contract specifies: no hashes, no identities, no approval content.
    """
    context = SubmissionGuardContext(
        # Resolved from the authenticated session in Phase 2. Never a request field.
        authenticated_user_id=None,
        application_id=id,
        application_owner_id=None,
        approval_exists=False,
        approval_revoked=False,
        approved_content_hash=None,
        current_content_hash=None,
        job_and_adapter_valid=False,
        already_submitted=False,
        # The caller did explicitly request submission; that predicate is true.
        explicit_user_submission_action=True,
        idempotency_key=idempotency_key,
        kill_switch_engaged=get_settings().kill_switch_enabled,
    )
    result = evaluate_submission_guard(context)
    raise GuardDeniedError(details=[check.value for check in result.failed_checks])


@router.get("/api/applications/{id}/history", status_code=501, summary="Read application history")
async def get_application_history(id: OpaqueId) -> None:
    """Return the approval, edit and submission audit trail. Phase 10."""
    not_implemented(_APPROVAL_PHASE)
