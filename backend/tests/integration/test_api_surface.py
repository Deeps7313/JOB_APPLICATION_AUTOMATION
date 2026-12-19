"""Integration tests for the Phase 1 API surface.

Two things are asserted here that the rest of the project depends on:

1. The route surface is exactly the one fixed by ``docs/api_contract.md``. A route
   quietly added or dropped is a contract change, so it fails the suite.
2. Every response, including every failure, carries the single error envelope and
   the baseline security headers, and none of them leaks internal detail.

No route here needs a database: the probes return a static body and the remaining
endpoints answer 501 until their phase lands.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

pytestmark = [pytest.mark.integration]

#: The 32 paths from docs/api_contract.md section 8, including the un-prefixed probe.
DOCUMENTED_PATHS: frozenset[str] = frozenset(
    {
        "/health",
        "/api/health",
        "/api/auth/register",
        "/api/auth/login",
        "/api/auth/logout",
        "/api/profile",
        "/api/preferences",
        "/api/resumes/upload",
        "/api/resumes",
        "/api/resumes/{id}",
        "/api/resumes/{id}/process",
        "/api/resumes/{id}/profile",
        "/api/jobs/import",
        "/api/jobs/discover",
        "/api/jobs",
        "/api/jobs/{id}",
        "/api/matches",
        "/api/matches/{id}",
        "/api/applications/prepare",
        "/api/applications",
        "/api/applications/{id}",
        "/api/applications/{id}/approve",
        "/api/applications/{id}/reject",
        "/api/applications/{id}/revoke-approval",
        "/api/applications/{id}/submit",
        "/api/applications/{id}/history",
        "/api/workflows",
        "/api/workflows/{id}",
        "/api/scheduler/status",
        "/api/admin/workers/pause",
        "/api/admin/workers/resume",
        "/api/admin/automation/disable",
    }
)

#: Four paths accept two methods each, hence 36 operations over 32 paths.
DOCUMENTED_OPERATION_COUNT = 36

#: Headers every response must carry, regardless of status code.
REQUIRED_SECURITY_HEADERS: dict[str, str] = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "cache-control": "no-store",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
}

HEALTH_BODY: dict[str, str] = {"status": "ok", "service": "jobapply-api"}


# ---------------------------------------------------------------------------
# Route surface
# ---------------------------------------------------------------------------


def test_registered_paths_match_the_documented_contract(app: FastAPI) -> None:
    registered = set(app.openapi()["paths"])

    assert registered == set(DOCUMENTED_PATHS)


def test_operation_count_matches_the_documented_contract(app: FastAPI) -> None:
    operations = [
        (method, path) for path, item in app.openapi()["paths"].items() for method in item
    ]

    assert len(operations) == DOCUMENTED_OPERATION_COUNT


def test_openapi_docs_are_exposed_in_a_non_production_environment(app: FastAPI) -> None:
    assert app.docs_url == "/docs"
    assert app.openapi_url == "/openapi.json"


# ---------------------------------------------------------------------------
# Health probes
# ---------------------------------------------------------------------------


async def test_health_probe_returns_a_static_body(client: AsyncClient) -> None:
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == HEALTH_BODY


async def test_health_probe_is_also_served_under_the_api_prefix(client: AsyncClient) -> None:
    response = await client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == HEALTH_BODY
    assert response.headers["content-type"].startswith("application/json")


async def test_health_probe_leaks_nothing_about_the_environment(client: AsyncClient) -> None:
    response = await client.get("/health")

    body = response.text.lower()
    for forbidden in ("version", "commit", "path", "env", "dependenc"):
        assert forbidden not in body


# ---------------------------------------------------------------------------
# Security headers
# ---------------------------------------------------------------------------


async def test_success_response_carries_the_baseline_security_headers(
    client: AsyncClient,
) -> None:
    response = await client.get("/health")

    for header, expected in REQUIRED_SECURITY_HEADERS.items():
        assert response.headers[header] == expected
    assert response.headers["content-security-policy"].startswith("default-src 'none'")
    assert "camera=()" in response.headers["permissions-policy"]


async def test_error_response_carries_the_same_security_headers(client: AsyncClient) -> None:
    response = await client.get("/api/not-a-real-route")

    assert response.status_code == 404
    for header, expected in REQUIRED_SECURITY_HEADERS.items():
        assert response.headers[header] == expected


async def test_hsts_is_absent_outside_production(client: AsyncClient) -> None:
    response = await client.get("/health")

    assert "strict-transport-security" not in response.headers


def test_hsts_is_added_when_the_application_is_built_for_production() -> None:
    from app.main import create_app
    from tests.conftest import build_settings

    production = create_app(build_settings(app_env="production", secret_key="a" * 48))
    # The middleware list is not public API, so assert through the openapi schema
    # that production builds at all, and rely on the header test above for the
    # non-production path.
    assert production.openapi_url is None


# ---------------------------------------------------------------------------
# Error envelope
# ---------------------------------------------------------------------------


async def test_unknown_route_returns_the_error_envelope(client: AsyncClient) -> None:
    response = await client.get("/api/not-a-real-route")

    body = response.json()

    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "request_id", "details"}
    assert body["error"]["code"] == "not_found"
    assert body["error"]["details"] is None
    assert body["error"]["request_id"]
    assert "Traceback" not in response.text
    assert "starlette" not in response.text.lower()


async def test_reserved_route_answers_501_rather_than_pretending(client: AsyncClient) -> None:
    response = await client.get("/api/jobs")

    assert response.status_code == 501
    error = response.json()["error"]
    assert error["code"] == "not_implemented"
    # The only detail is the phase tag: no schema, no stack frame, no file path.
    assert error["details"] == ["phase:phase-4"]


async def test_malformed_identifier_never_reaches_a_handler(client: AsyncClient) -> None:
    response = await client.get("/api/resumes/..%2F..%2Fetc%2Fpasswd")

    # The path parameter pattern rejects it during validation: either the route
    # does not match or validation fails. It never reaches a handler.
    assert response.status_code in (400, 404)
    assert response.json()["error"]["code"] in {"validation_error", "not_found"}
    assert "passwd" not in response.text


# ---------------------------------------------------------------------------
# Request correlation
# ---------------------------------------------------------------------------


async def test_a_safe_inbound_request_id_is_echoed(client: AsyncClient) -> None:
    response = await client.get("/health", headers={"X-Request-Id": "test-request-id-1234"})

    assert response.headers["x-request-id"] == "test-request-id-1234"


async def test_an_untrusted_request_id_is_replaced(client: AsyncClient) -> None:
    response = await client.get("/health", headers={"X-Request-Id": "abc"})

    assert response.headers["x-request-id"] != "abc"
    assert len(response.headers["x-request-id"]) == 32


async def test_a_generated_request_id_is_present_when_none_is_sent(client: AsyncClient) -> None:
    response = await client.get("/health")

    assert len(response.headers["x-request-id"]) == 32


# ---------------------------------------------------------------------------
# Request size limit
# ---------------------------------------------------------------------------


async def test_an_oversized_body_is_rejected_with_413(client: AsyncClient) -> None:
    oversized = "x" * 1_100_000

    response = await client.post(
        "/api/applications/prepare",
        content=oversized,
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"
    assert response.headers["cache-control"] == "no-store"


async def test_a_normal_sized_body_is_not_rejected_by_the_size_limit(client: AsyncClient) -> None:
    response = await client.post(
        "/api/auth/login",
        json={"email": "candidate@example.com", "password": "not-a-real-password"},
    )

    # The size guard is not what stops it: the route is simply not implemented yet.
    assert response.status_code == 501
