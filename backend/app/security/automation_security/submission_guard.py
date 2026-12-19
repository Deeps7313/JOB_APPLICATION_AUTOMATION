"""Authoritative submission guard for JobApply AI.

This module is the single place in the codebase that decides whether an
application submission may proceed. It is deliberately pure: standard library
only, no database session, no web framework, no LLM, no browser. Callers pass a
fully resolved :class:`SubmissionGuardContext` and receive a
:class:`GuardResult`.

Design rules enforced here (see docs/security_design.md, boundary 05):

- Every check must pass. There is no "override" flag and no debug bypass.
- Approval is bound to a content hash. If the approved content changed after
  approval, the hash no longer matches and submission is denied.
- The candidate identity must come from the authenticated session and must own
  the application. Identity supplied by a client payload is never trusted; it
  arrives here already resolved by the server.
- An idempotency key is mandatory so an accidental duplicate execution cannot
  create a second submission.
- An engaged kill switch blocks all new submission attempts.

Implemented in Phase 1 as the fixed contract; the persistence-backed caller and
the Playwright adapter land in Phase 11.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any, Final

__all__ = [
    "CONTENT_HASH_ALGORITHM",
    "GuardCheck",
    "GuardDecision",
    "GuardResult",
    "SubmissionDeniedError",
    "SubmissionGuardContext",
    "compute_content_hash",
    "evaluate_submission_guard",
    "require_submission_allowed",
]

CONTENT_HASH_ALGORITHM: Final[str] = "sha256"
_HEX_DIGITS: Final[frozenset[str]] = frozenset("0123456789abcdef")
_SHA256_HEX_LENGTH: Final[int] = 64


class GuardCheck(str, Enum):
    """Individual predicates of the submission guard boolean expression."""

    AUTHENTICATED_USER = "authenticated_user"
    APPLICATION_OWNER_MATCHES = "application_owner_matches"
    APPROVAL_EXISTS = "approval_exists"
    APPROVAL_NOT_REVOKED = "approval_not_revoked"
    CONTENT_HASH_MATCHES = "content_hash_matches"
    JOB_AND_ADAPTER_VALID = "job_and_adapter_valid"
    NOT_ALREADY_SUBMITTED = "not_already_submitted"
    EXPLICIT_USER_SUBMISSION_ACTION = "explicit_user_submission_action"
    IDEMPOTENCY_KEY_PRESENT = "idempotency_key_present"
    KILL_SWITCH_DISENGAGED = "kill_switch_disengaged"


class GuardDecision(str, Enum):
    """Outcome of a guard evaluation."""

    ALLOW = "allow"
    DENY = "deny"


class SubmissionDeniedError(Exception):
    """Raised when a caller attempts to submit without a passing guard result.

    Carries only the failed check names. It never carries content, hashes or
    identity values, so it is safe to propagate into logs and API responses.
    """

    def __init__(self, failed_checks: Sequence[GuardCheck]) -> None:
        self.failed_checks = tuple(failed_checks)
        names = ", ".join(check.value for check in self.failed_checks) or "unknown"
        super().__init__(f"submission denied: {names}")


@dataclass(frozen=True, slots=True)
class SubmissionGuardContext:
    """Everything the guard needs, resolved server-side before evaluation.

    No field is optional-by-omission for convenience: missing facts must be
    represented explicitly (``None``, ``False``) so a partial lookup fails closed.
    """

    # --- identity, resolved from the authenticated session -----------------
    authenticated_user_id: str | None
    application_id: str
    application_owner_id: str | None

    # --- approval state ----------------------------------------------------
    approval_exists: bool
    approval_revoked: bool
    approved_content_hash: str | None
    current_content_hash: str | None

    # --- job / adapter / lifecycle state -----------------------------------
    job_and_adapter_valid: bool
    already_submitted: bool
    explicit_user_submission_action: bool

    # --- idempotency and incident response ---------------------------------
    idempotency_key: str | None
    kill_switch_engaged: bool = False


@dataclass(frozen=True, slots=True)
class GuardResult:
    """Result of a guard evaluation. Denials list every failed predicate."""

    decision: GuardDecision
    failed_checks: tuple[GuardCheck, ...]

    @property
    def allowed(self) -> bool:
        return self.decision is GuardDecision.ALLOW

    @property
    def denied(self) -> bool:
        return self.decision is GuardDecision.DENY


def _is_sha256_hex(value: str | None) -> bool:
    """Return True only for a canonical lowercase 64-character SHA-256 digest."""
    if not isinstance(value, str) or len(value) != _SHA256_HEX_LENGTH:
        return False
    return all(character in _HEX_DIGITS for character in value)


def compute_content_hash(payload: Mapping[str, Any]) -> str:
    """Hash the exact approved content for hash-bound approval.

    The payload is serialized canonically: keys sorted, no insignificant
    whitespace, ASCII-only escapes. Two semantically identical payloads produce
    the same digest regardless of dictionary insertion order.
    """
    if not isinstance(payload, Mapping):
        raise TypeError("payload must be a mapping")
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
        default=_reject_non_json_value,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _reject_non_json_value(value: Any) -> Any:
    """Fail closed on payload values that cannot be canonically serialized."""
    raise TypeError(f"unsupported value in approved content: {type(value).__name__}")


def _content_hash_matches(approved: str | None, current: str | None) -> bool:
    """Compare hashes in constant time, requiring both to be valid digests."""
    if not _is_sha256_hex(approved) or not _is_sha256_hex(current):
        return False
    assert approved is not None and current is not None  # narrowed by _is_sha256_hex
    return hmac.compare_digest(approved, current)


def evaluate_submission_guard(context: SubmissionGuardContext) -> GuardResult:
    """Evaluate the full guard expression and return every failed predicate.

    The boolean expression (docs/security_design.md, boundary 05):

        authenticated_user
            AND application_owner_matches
            AND approval_exists
            AND approval_not_revoked
            AND content_hash_matches
            AND job_and_adapter_valid
            AND not_already_submitted
            AND explicit_user_submission_action
            AND idempotency_key_present
            AND kill_switch_disengaged
    """
    failures: list[GuardCheck] = []

    if not context.authenticated_user_id:
        failures.append(GuardCheck.AUTHENTICATED_USER)

    owner_matches = (
        context.application_owner_id is not None
        and context.authenticated_user_id is not None
        and hmac.compare_digest(context.authenticated_user_id, context.application_owner_id)
    )
    if not owner_matches:
        failures.append(GuardCheck.APPLICATION_OWNER_MATCHES)

    if not context.approval_exists:
        failures.append(GuardCheck.APPROVAL_EXISTS)

    if context.approval_exists and context.approval_revoked:
        failures.append(GuardCheck.APPROVAL_NOT_REVOKED)
    elif not context.approval_exists:
        # No approval means nothing to revoke; report only the missing approval.
        pass

    if not _content_hash_matches(context.approved_content_hash, context.current_content_hash):
        failures.append(GuardCheck.CONTENT_HASH_MATCHES)

    if not context.job_and_adapter_valid:
        failures.append(GuardCheck.JOB_AND_ADAPTER_VALID)

    if context.already_submitted:
        failures.append(GuardCheck.NOT_ALREADY_SUBMITTED)

    if not context.explicit_user_submission_action:
        failures.append(GuardCheck.EXPLICIT_USER_SUBMISSION_ACTION)

    if not context.idempotency_key or not context.idempotency_key.strip():
        failures.append(GuardCheck.IDEMPOTENCY_KEY_PRESENT)

    if context.kill_switch_engaged:
        failures.append(GuardCheck.KILL_SWITCH_DISENGAGED)

    decision = GuardDecision.ALLOW if not failures else GuardDecision.DENY
    return GuardResult(decision=decision, failed_checks=tuple(failures))


def require_submission_allowed(context: SubmissionGuardContext) -> GuardResult:
    """Evaluate the guard and raise :class:`SubmissionDeniedError` on denial.

    Adapters call this immediately before the irreversible browser action, so a
    denial cannot be ignored by accident.
    """
    result = evaluate_submission_guard(context)
    if result.denied:
        raise SubmissionDeniedError(result.failed_checks)
    return result
