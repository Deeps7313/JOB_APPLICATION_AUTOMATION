"""Liveness probes.

These are the only endpoints implemented in Phase 1. They report a static
service name and nothing else: no version, no filesystem paths, no dependency
status, no environment name.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.schemas.common import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
async def health() -> HealthResponse:
    """Return static liveness information."""
    return HealthResponse()


@router.get(
    "/api/health",
    response_model=HealthResponse,
    summary="Liveness probe (API prefix)",
)
async def health_api() -> HealthResponse:
    """Same probe under the `/api` prefix, used by the reverse proxy."""
    return HealthResponse()
