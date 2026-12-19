"""Request-scoped ASGI middleware: correlation ids and body size limits.

Both are pure ASGI middleware. They are intentionally outside
``BaseHTTPMiddleware`` so streaming bodies and exception propagation behave
predictably.
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from collections.abc import Mapping

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-Id"
# Only accept an inbound id that cannot inject anything into logs or headers.
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9\-_.]{8,64}$")


class _BodyTooLargeError(Exception):
    """Internal signal raised while streaming an oversized request body."""


def _error_body(code: str, message: str, request_id: str | None) -> bytes:
    payload = {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id,
            "details": None,
        }
    }
    return json.dumps(payload, ensure_ascii=True).encode("utf-8")


async def _send_json_error(
    send: Send, *, status: int, code: str, message: str, request_id: str | None
) -> None:
    body = _error_body(code, message, request_id)
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"x-request-id", (request_id or "unknown").encode("ascii")),
                (b"cache-control", b"no-store"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class RequestIdMiddleware:
    """Assign a correlation id, expose it on `request.state`, and log the request.

    Inbound `X-Request-Id` values are accepted only when they match a strict
    pattern; otherwise a fresh UUID is generated. The query string is never
    logged because it can carry sensitive values.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex
        for raw_name, raw_value in scope.get("headers", []):
            if raw_name.lower() == REQUEST_ID_HEADER.lower().encode("ascii"):
                candidate = raw_value.decode("latin-1").strip()
                if _SAFE_REQUEST_ID.match(candidate):
                    request_id = candidate
                break

        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        started = time.perf_counter()
        status_holder = {"status": 0}

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = int(message["status"])
                MutableHeaders(scope=message).setdefault(REQUEST_ID_HEADER, request_id)
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            logger.info(
                "request",
                extra={
                    "request_id": request_id,
                    "method": scope.get("method"),
                    "path": scope.get("path"),
                    "status": status_holder["status"],
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )


class MaxBodySizeMiddleware:
    """Reject request bodies larger than a configured limit.

    Enforced twice: an upfront `Content-Length` check, and a streaming counter
    for chunked bodies that declare no length. `path_limits` allows a larger
    limit for the upload route without loosening the global default.
    """

    def __init__(
        self, app: ASGIApp, *, default_limit: int, path_limits: Mapping[str, int] | None = None
    ) -> None:
        self.app = app
        self.default_limit = default_limit
        self.path_limits = dict(path_limits or {})

    def _limit_for(self, path: str) -> int:
        return self.path_limits.get(path, self.default_limit)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = self._limit_for(scope.get("path", ""))
        request_id = scope.get("state", {}).get("request_id")

        declared_length: int | None = None
        for raw_name, raw_value in scope.get("headers", []):
            if raw_name.lower() == b"content-length":
                try:
                    declared_length = int(raw_value.decode("ascii").strip())
                except (ValueError, UnicodeDecodeError):
                    declared_length = None
                break

        if declared_length is not None and declared_length > limit:
            await _send_json_error(
                send,
                status=413,
                code="file_too_large",
                message="The request payload is too large.",
                request_id=request_id,
            )
            return

        received = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _BodyTooLargeError
            return message

        async def send_tracking(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, send_tracking)
        except _BodyTooLargeError:
            if not response_started:
                await _send_json_error(
                    send,
                    status=413,
                    code="file_too_large",
                    message="The request payload is too large.",
                    request_id=request_id,
                )
