"""Unit tests for the authoritative submission guard.

These tests pin the safety boundary described in ``docs/security_design.md``
(boundary 05). The guard is the only place in the system that decides whether a
submission may proceed, so its contract is asserted predicate by predicate:

- every predicate must hold, and each one denies on its own;
- a denial reports *all* failed predicates, never a subset;
- approved content is bound to a SHA-256 digest, so any edit after approval
  invalidates the approval;
- a value that is not a canonical digest fails closed rather than comparing
  loosely;
- a denial message carries check names only: no identity, no digest, no content.

The guard is pure (standard library only), so these tests need no database, web
framework or browser.
"""

from __future__ import annotations

import dataclasses

import pytest

from app.automation import submission_guard as automation_facade
from app.security.automation_security.submission_guard import (
    GuardCheck,
    GuardDecision,
    SubmissionDeniedError,
    SubmissionGuardContext,
    compute_content_hash,
    evaluate_submission_guard,
    require_submission_allowed,
)

pytestmark = [pytest.mark.unit, pytest.mark.security]

CANDIDATE_ID = "candidate-a"
OTHER_CANDIDATE_ID = "candidate-b"
APPLICATION_ID = "application-1"

APPROVED_CONTENT: dict[str, object] = {
    "cover_letter": "Dear Hiring Manager, I built a movie revenue predictor.",
    "resume_version": 2,
    "answers": [{"question": "Describe your Python experience", "answer": "Pandas, scikit-learn"}],
}


def approved_digest() -> str:
    """Digest of the exact content the candidate approved."""
    return compute_content_hash(APPROVED_CONTENT)


def make_context(**overrides: object) -> SubmissionGuardContext:
    """A fully authorised context; each test overrides one field to deny it."""
    base = SubmissionGuardContext(
        authenticated_user_id=CANDIDATE_ID,
        application_id=APPLICATION_ID,
        application_owner_id=CANDIDATE_ID,
        approval_exists=True,
        approval_revoked=False,
        approved_content_hash=approved_digest(),
        current_content_hash=approved_digest(),
        job_and_adapter_valid=True,
        already_submitted=False,
        explicit_user_submission_action=True,
        idempotency_key="idem-key-0001",
        kill_switch_engaged=False,
    )
    return dataclasses.replace(base, **overrides)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Allow path
# ---------------------------------------------------------------------------


def test_fully_authorised_context_is_allowed() -> None:
    result = evaluate_submission_guard(make_context())

    assert result.decision is GuardDecision.ALLOW
    assert result.allowed is True
    assert result.denied is False
    assert result.failed_checks == ()


# ---------------------------------------------------------------------------
# Deny path: one predicate at a time
# ---------------------------------------------------------------------------

_EDITED_DIGEST = compute_content_hash({**APPROVED_CONTENT, "resume_version": 3})

_DENY_CASES: tuple[tuple[dict[str, object], GuardCheck], ...] = (
    ({"authenticated_user_id": None}, GuardCheck.AUTHENTICATED_USER),
    ({"authenticated_user_id": ""}, GuardCheck.AUTHENTICATED_USER),
    ({"application_owner_id": OTHER_CANDIDATE_ID}, GuardCheck.APPLICATION_OWNER_MATCHES),
    ({"application_owner_id": None}, GuardCheck.APPLICATION_OWNER_MATCHES),
    ({"approval_exists": False, "approved_content_hash": None}, GuardCheck.APPROVAL_EXISTS),
    ({"approval_revoked": True}, GuardCheck.APPROVAL_NOT_REVOKED),
    ({"current_content_hash": _EDITED_DIGEST}, GuardCheck.CONTENT_HASH_MATCHES),
    ({"approved_content_hash": None}, GuardCheck.CONTENT_HASH_MATCHES),
    ({"current_content_hash": None}, GuardCheck.CONTENT_HASH_MATCHES),
    ({"job_and_adapter_valid": False}, GuardCheck.JOB_AND_ADAPTER_VALID),
    ({"already_submitted": True}, GuardCheck.NOT_ALREADY_SUBMITTED),
    (
        {"explicit_user_submission_action": False},
        GuardCheck.EXPLICIT_USER_SUBMISSION_ACTION,
    ),
    ({"idempotency_key": None}, GuardCheck.IDEMPOTENCY_KEY_PRESENT),
    ({"idempotency_key": ""}, GuardCheck.IDEMPOTENCY_KEY_PRESENT),
    ({"idempotency_key": "   "}, GuardCheck.IDEMPOTENCY_KEY_PRESENT),
    ({"kill_switch_engaged": True}, GuardCheck.KILL_SWITCH_DISENGAGED),
)


@pytest.mark.parametrize(("overrides", "expected"), _DENY_CASES)
def test_single_missing_fact_denies(overrides: dict[str, object], expected: GuardCheck) -> None:
    result = evaluate_submission_guard(make_context(**overrides))

    assert result.decision is GuardDecision.DENY
    assert result.denied is True
    assert expected in result.failed_checks


# ---------------------------------------------------------------------------
# The core invariant: approval is bound to exact content
# ---------------------------------------------------------------------------


def test_editing_approved_content_after_approval_denies_on_the_hash_alone() -> None:
    edited = compute_content_hash({**APPROVED_CONTENT, "cover_letter": "A different letter."})

    result = evaluate_submission_guard(make_context(current_content_hash=edited))

    # Nothing else is wrong, so the hash must be the only failed predicate.
    assert result.failed_checks == (GuardCheck.CONTENT_HASH_MATCHES,)


def test_approval_of_another_application_cannot_authorise_this_one() -> None:
    other_application_digest = compute_content_hash({"cover_letter": "Another application."})

    result = evaluate_submission_guard(
        make_context(
            approved_content_hash=other_application_digest,
            current_content_hash=approved_digest(),
        )
    )

    assert result.failed_checks == (GuardCheck.CONTENT_HASH_MATCHES,)


@pytest.mark.parametrize(
    "value",
    [
        "",
        "not-a-digest",
        "0" * 63,
        "0" * 65,
        "z" * 64,
        "A" * 64,
        None,
    ],
)
def test_non_canonical_digest_values_fail_closed(value: str | None) -> None:
    result = evaluate_submission_guard(make_context(current_content_hash=value))

    assert GuardCheck.CONTENT_HASH_MATCHES in result.failed_checks


def test_revoked_approval_cannot_authorise_a_submission() -> None:
    result = evaluate_submission_guard(make_context(approval_revoked=True))

    assert result.failed_checks == (GuardCheck.APPROVAL_NOT_REVOKED,)


def test_kill_switch_blocks_an_otherwise_fully_approved_application() -> None:
    result = evaluate_submission_guard(make_context(kill_switch_engaged=True))

    assert result.failed_checks == (GuardCheck.KILL_SWITCH_DISENGAGED,)


# ---------------------------------------------------------------------------
# Reporting behaviour
# ---------------------------------------------------------------------------


def test_every_failed_predicate_is_reported_at_once() -> None:
    result = evaluate_submission_guard(
        SubmissionGuardContext(
            authenticated_user_id=None,
            application_id=APPLICATION_ID,
            application_owner_id=OTHER_CANDIDATE_ID,
            approval_exists=False,
            approval_revoked=False,
            approved_content_hash=None,
            current_content_hash=None,
            job_and_adapter_valid=False,
            already_submitted=True,
            explicit_user_submission_action=False,
            idempotency_key=None,
            kill_switch_engaged=True,
        )
    )

    assert result.denied is True
    # APPROVAL_NOT_REVOKED is absent because there is no approval to revoke.
    assert set(result.failed_checks) == {
        GuardCheck.AUTHENTICATED_USER,
        GuardCheck.APPLICATION_OWNER_MATCHES,
        GuardCheck.APPROVAL_EXISTS,
        GuardCheck.CONTENT_HASH_MATCHES,
        GuardCheck.JOB_AND_ADAPTER_VALID,
        GuardCheck.NOT_ALREADY_SUBMITTED,
        GuardCheck.EXPLICIT_USER_SUBMISSION_ACTION,
        GuardCheck.IDEMPOTENCY_KEY_PRESENT,
        GuardCheck.KILL_SWITCH_DISENGAGED,
    }


def test_denial_error_exposes_check_names_only() -> None:
    context = make_context(already_submitted=True)

    with pytest.raises(SubmissionDeniedError) as excinfo:
        require_submission_allowed(context)

    error = excinfo.value
    message = str(error)

    assert error.failed_checks == (GuardCheck.NOT_ALREADY_SUBMITTED,)
    assert "not_already_submitted" in message
    # The error must not be a channel for identity or content.
    assert CANDIDATE_ID not in message
    assert context.approved_content_hash is not None
    assert context.approved_content_hash not in message
    assert "cover_letter" not in message
    assert "movie revenue" not in message


def test_require_submission_allowed_returns_the_result_when_allowed() -> None:
    result = require_submission_allowed(make_context())

    assert result.allowed is True
    assert result.failed_checks == ()


# ---------------------------------------------------------------------------
# Content hashing
# ---------------------------------------------------------------------------


def test_content_hash_is_independent_of_key_order() -> None:
    assert compute_content_hash({"b": 1, "a": 2}) == compute_content_hash({"a": 2, "b": 1})


def test_content_hash_is_independent_of_nested_key_order() -> None:
    first = {"answers": [{"question": "q", "answer": "a"}]}
    second = {"answers": [{"answer": "a", "question": "q"}]}

    assert compute_content_hash(first) == compute_content_hash(second)


def test_content_hash_is_a_lowercase_sha256_digest() -> None:
    digest = compute_content_hash({"a": 1})

    assert len(digest) == 64
    assert set(digest) <= set("0123456789abcdef")


def test_content_hash_changes_when_a_single_field_changes() -> None:
    original = compute_content_hash({"cover_letter": "same", "resume_version": 2})
    changed = compute_content_hash({"cover_letter": "same", "resume_version": 3})

    assert original != changed


@pytest.mark.parametrize(
    "payload",
    [
        {"when": object()},
        {"payload": {1, 2, 3}},
        {"nested": {"bad": object()}},
    ],
)
def test_content_hash_rejects_values_that_cannot_be_serialised_canonically(
    payload: dict[str, object],
) -> None:
    with pytest.raises(TypeError):
        compute_content_hash(payload)


def test_content_hash_rejects_a_non_mapping_payload() -> None:
    with pytest.raises(TypeError):
        compute_content_hash(["not", "a", "mapping"])  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Structural guarantees
# ---------------------------------------------------------------------------


def test_automation_layer_reexports_the_single_guard_implementation() -> None:
    """There must be exactly one guard, not a second copy in the automation layer."""
    assert automation_facade.evaluate_submission_guard is evaluate_submission_guard
    assert automation_facade.compute_content_hash is compute_content_hash
    assert automation_facade.SubmissionGuardContext is SubmissionGuardContext


def test_guard_offers_no_override_switch() -> None:
    """A bypass flag would defeat the boundary, so none may exist."""
    import inspect

    for callable_object in (evaluate_submission_guard, require_submission_allowed):
        parameter_names = set(inspect.signature(callable_object).parameters)
        assert parameter_names == {"context"}
