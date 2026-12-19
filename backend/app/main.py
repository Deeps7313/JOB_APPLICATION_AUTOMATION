"""FastAPI application factory for the JobApply AI backend.

Phase 1 wires everything that must be fixed before feature work starts: the
middleware stack, the single error envelope and the complete route surface from
`docs/api_contract.md`. Only the two health probes return data; every other route
answers 501 until its phase lands, so the surface is honest rather than stubbed.

Middleware order (outermost first) is deliberate:

1. `RequestIdMiddleware`        - correlation id exists before anything can fail.
2. `SecurityHeadersMiddleware`  - headers on every response, including errors.
3. `CORSMiddleware`             - an allowlisted origin still gets CORS headers
                                  on a 413 or 500, so the browser can read it.
4. `MaxBodySizeMiddleware`      - smallest blast radius: it can only reject bodies.

The CORS allowlist comes from settings and is validated at startup; `*` is
rejected there because credentialed requests plus a wildcard origin would let any
site read authenticated responses.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    admin,
    applications,
    auth,
    health,
    jobs,
    matches,
    profile,
    resumes,
    workflows,
)
from app.core.config import Settings, get_settings
from app.core.error_handlers import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import MaxBodySizeMiddleware, RequestIdMiddleware
from app.core.security_headers import SecurityHeadersMiddleware

logger = logging.getLogger(__name__)

# Only the verbs and request headers the frontend actually uses.
_ALLOWED_CORS_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
_ALLOWED_CORS_HEADERS = ("Accept", "Content-Type", "Idempotency-Key", "X-Request-Id")
_MAX_CORS_AGE_SECONDS = 600

# Routes allowed to carry a body larger than the global JSON limit.
_LARGE_BODY_PATHS = ("/api/resumes/upload",)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the ASGI application.

    A factory rather than a module-level object only: tests build isolated
    instances and the worker reuses the same configuration path. The module-level
    `app` below is the conventional entry point for `uvicorn app.main:app`.
    """
    resolved = settings or get_settings()
    configure_logging(resolved)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        logger.info("application_startup", extra={"app_env": resolved.app_env})
        yield
        logger.info("application_shutdown", extra={"app_env": resolved.app_env})

    app = FastAPI(
        title=resolved.app_name,
        docs_url="/docs" if resolved.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if resolved.docs_enabled else None,
        lifespan=lifespan,
    )

    app.add_middleware(
        MaxBodySizeMiddleware,
        default_limit=resolved.max_request_bytes,
        path_limits={path: resolved.max_upload_bytes for path in _LARGE_BODY_PATHS},
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.cors_origins,
        allow_credentials=True,
        allow_methods=list(_ALLOWED_CORS_METHODS),
        allow_headers=list(_ALLOWED_CORS_HEADERS),
        max_age=_MAX_CORS_AGE_SECONDS,
    )
    app.add_middleware(SecurityHeadersMiddleware, hsts=resolved.is_production)
    app.add_middleware(RequestIdMiddleware)

    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(profile.router)
    app.include_router(resumes.router)
    app.include_router(jobs.router)
    app.include_router(matches.router)
    app.include_router(applications.router)
    app.include_router(workflows.router)
    app.include_router(admin.router)

    return app


app = create_app()
