"""Delegating facade for the submission guard used by the automation layer.

There is exactly one implementation of the submission guard and it lives in
``app.security.automation_security.submission_guard``. This module exists only so
automation code has a convenient import path; it re-exports, it never
re-implements. Do not add logic here: anything that decides whether a submission
may proceed belongs in the security module so both the API layer and the browser
worker evaluate identical rules.
"""

from __future__ import annotations

from app.security.automation_security.submission_guard import (
    CONTENT_HASH_ALGORITHM,
    GuardCheck,
    GuardDecision,
    GuardResult,
    SubmissionDeniedError,
    SubmissionGuardContext,
    compute_content_hash,
    evaluate_submission_guard,
    require_submission_allowed,
)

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
