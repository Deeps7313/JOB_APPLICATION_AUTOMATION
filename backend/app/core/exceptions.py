"""Typed application error hierarchy.

Deliberately framework-free: the security modules import these errors and must
be unit-testable without a web framework. HTTP wiring lives in
``app.core.error_handlers``.

Rules for every error in this module:

- ``message`` is safe to return to a client. It never contains file paths, SQL,
  stack traces, dependency versions, tokens or personal data.
- ``details`` is a list of short, non-sensitive identifiers (for example failed
  guard check names). Never raw exception text.
- Internal context belongs in logs via ``logger.exception``, not in the response.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

__all__ = [
    "AccountLockedError",
    "AppError",
    "ConflictError",
    "DependencyUnavailableError",
    "ForbiddenError",
    "GuardDeniedError",
    "InternalAppError",
    "KillSwitchError",
    "NotFoundError",
    "NotImplementedFeatureError",
    "PayloadTooLargeError",
    "RateLimitedError",
    "UnauthorizedError",
    "UnprocessableAppError",
    "UnsupportedMediaTypeError",
    "ValidationAppError",
]


class AppError(Exception):
    """Base error carrying a stable machine code and a client-safe message."""

    code: str = "internal_error"
    status_code: int = 500
    default_message: str = "An internal error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: Sequence[str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.message = message or self.default_message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details: list[str] | None = list(details) if details else None
        self.headers: dict[str, str] = dict(headers) if headers else {}
        super().__init__(self.message)

    def to_payload(self) -> dict[str, Any]:
        """Shape for the API error envelope (request_id is added by the handler)."""
        return {
            "code": self.code,
            "message": self.message,
            "details": self.details,
        }


class ValidationAppError(AppError):
    """Request failed validation (400)."""

    code = "validation_error"
    status_code = 400
    default_message = "The request could not be processed."


class UnauthorizedError(AppError):
    """Missing or invalid authentication (401)."""

    code = "authentication_required"
    status_code = 401
    default_message = "Authentication is required."


class AccountLockedError(AppError):
    """Account temporarily locked after repeated failures (423)."""

    code = "account_locked"
    status_code = 423
    default_message = "This account is temporarily locked. Try again later."


class ForbiddenError(AppError):
    """Authenticated but not permitted for this action (403)."""

    code = "forbidden_role"
    status_code = 403
    default_message = "You are not permitted to perform this action."


class GuardDeniedError(AppError):
    """The submission guard refused the attempt (403).

    `details` carries the failed check names only - never hashes or identity.
    """

    code = "submission_guard_denied"
    status_code = 403
    default_message = "Submission was not permitted."


class NotFoundError(AppError):
    """Object missing, deleted, or not owned by the session identity (404).

    Cross-tenant access deliberately returns 404 so the API does not confirm
    that another candidate's identifier exists.
    """

    code = "not_found"
    status_code = 404
    default_message = "The requested resource was not found."


class ConflictError(AppError):
    """State conflict (409). Subclasses and callers supply a specific code."""

    code = "conflict"
    status_code = 409
    default_message = "The request conflicts with the current state."


class PayloadTooLargeError(AppError):
    """Request or upload exceeds the configured limit (413)."""

    code = "file_too_large"
    status_code = 413
    default_message = "The request payload is too large."


class UnsupportedMediaTypeError(AppError):
    """Content type or file type is not accepted (415)."""

    code = "unsupported_media_type"
    status_code = 415
    default_message = "The submitted file type is not supported."


class UnprocessableAppError(AppError):
    """Well-formed request that cannot be processed (422)."""

    code = "unprocessable"
    status_code = 422
    default_message = "The request could not be processed."


class RateLimitedError(AppError):
    """Rate limit exceeded (429)."""

    code = "rate_limit_exceeded"
    status_code = 429
    default_message = "Too many requests. Try again later."

    def __init__(self, retry_after_seconds: int = 60, **kwargs: Any) -> None:
        extra_headers = {"Retry-After": str(max(1, int(retry_after_seconds)))}
        merged = {**extra_headers, **(kwargs.pop("headers", None) or {})}
        super().__init__(headers=merged, **kwargs)


class KillSwitchError(AppError):
    """Automation or submissions are administratively disabled (423)."""

    code = "kill_switch_engaged"
    status_code = 423
    default_message = "This operation is temporarily disabled."


class DependencyUnavailableError(AppError):
    """A required dependency is unavailable (503)."""

    code = "dependency_unavailable"
    status_code = 503
    default_message = "A required service is temporarily unavailable."


class NotImplementedFeatureError(AppError):
    """Route is fixed by the contract but its phase has not started (501)."""

    code = "not_implemented"
    status_code = 501
    default_message = "This endpoint is not implemented yet."


class InternalAppError(AppError):
    """Unhandled failure. The client sees a generic message (500)."""

    code = "internal_error"
    status_code = 500
    default_message = "An internal error occurred."
