"""HTTP error responses for every failure path.

Guarantees a single response envelope and that no internal detail leaks:

    {"error": {"code": "...", "message": "...", "request_id": "...", "details": null}}

In particular, Pydantic validation errors are reduced to field locations and
error types: the raw `input` value in a validation error may be the submitted
password, so it is never echoed.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.exceptions import AppError

logger = logging.getLogger(__name__)

_SAFE_HTTP_MESSAGES: dict[int, tuple[str, str]] = {
    400: ("validation_error", "The request could not be processed."),
    401: ("authentication_required", "Authentication is required."),
    403: ("forbidden_role", "You are not permitted to perform this action."),
    404: ("not_found", "The requested resource was not found."),
    405: ("method_not_allowed", "The method is not allowed for this resource."),
    409: ("conflict", "The request conflicts with the current state."),
    413: ("file_too_large", "The request payload is too large."),
    415: ("unsupported_media_type", "The submitted file type is not supported."),
    422: ("unprocessable", "The request could not be processed."),
    429: ("rate_limit_exceeded", "Too many requests. Try again later."),
    500: ("internal_error", "An internal error occurred."),
    501: ("not_implemented", "This endpoint is not implemented yet."),
    503: ("dependency_unavailable", "A required service is temporarily unavailable."),
}


def _request_id(request: Request) -> str | None:
    value = getattr(request.state, "request_id", None)
    return value if isinstance(value, str) else None


def build_error_envelope(
    code: str,
    message: str,
    *,
    request_id: str | None,
    details: list[str] | None = None,
) -> dict[str, Any]:
    """Build the standard error envelope."""
    return {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id,
            "details": details,
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Register handlers for application, validation, HTTP and unhandled errors."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_envelope(
                exc.code, exc.message, request_id=_request_id(request), details=exc.details
            ),
            headers=exc.headers or None,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Field location and error type only - never the raw input value.
        details: list[str] = []
        for error in exc.errors()[:20]:
            location = ".".join(str(part) for part in error.get("loc", ()))
            error_type = str(error.get("type", "invalid"))
            details.append(f"{location}:{error_type}")
        return JSONResponse(
            status_code=400,
            content=build_error_envelope(
                "validation_error",
                "The request could not be processed.",
                request_id=_request_id(request),
                details=details or None,
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code, message = _SAFE_HTTP_MESSAGES.get(
            exc.status_code, ("error", "The request could not be processed.")
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_envelope(code, message, request_id=_request_id(request)),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        # Log the traceback server-side; return nothing about it to the client.
        logger.error(
            "unhandled_exception",
            extra={
                "request_id": _request_id(request),
                "method": request.method,
                "path": request.url.path,
                "error_type": type(exc).__name__,
            },
            exc_info=exc,
        )
        return JSONResponse(
            status_code=500,
            content=build_error_envelope(
                "internal_error",
                "An internal error occurred.",
                request_id=_request_id(request),
            ),
        )
