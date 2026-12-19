"""Baseline security response headers.

Implemented as pure ASGI middleware so it costs nothing per request and cannot be
bypassed by an exception raised inside a `BaseHTTPMiddleware` wrapper.

These headers are the API's default posture. The frontend is served by its own
origin and sets its own CSP.
"""

from __future__ import annotations

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# The API serves JSON, not HTML: nothing may be loaded, framed or embedded.
API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"

_STATIC_HEADERS: tuple[tuple[str, str], ...] = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Content-Security-Policy", API_CSP),
    (
        "Permissions-Policy",
        "accelerometer=(), camera=(), geolocation=(), gyroscope=(), magnetometer=(), "
        "microphone=(), payment=(), usb=()",
    ),
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
    # Responses are per-session data; nothing should be cached by a proxy or browser.
    ("Cache-Control", "no-store"),
)


class SecurityHeadersMiddleware:
    """Attach the baseline security headers to every HTTP response."""

    def __init__(self, app: ASGIApp, *, hsts: bool = False, hsts_max_age: int = 31_536_000) -> None:
        self.app = app
        self._headers: list[tuple[str, str]] = list(_STATIC_HEADERS)
        if hsts:
            self._headers.append(
                ("Strict-Transport-Security", f"max-age={hsts_max_age}; includeSubDomains")
            )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in self._headers:
                    # setdefault: never overwrite a header a handler set deliberately.
                    headers.setdefault(name, value)
            await send(message)

        await self.app(scope, receive, send_with_headers)
