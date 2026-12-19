"""Security boundary tests for the HTTP surface.

Phase 1 has no authentication yet, so what can be proven here is the part of the
boundary that already exists:

- the CORS allowlist grants credentialed access to allowlisted origins only;
- the submission route fails closed and cannot be talked into a different answer
  by anything in the request payload;
- the guard's reported details are restricted to check names;
- error responses carry no stack trace, no dependency name and no echoed input.

The controls that need later phases - cross-candidate object access, upload
validation, RAG isolation, prompt injection - are listed with their owning phase
in ``tests/security/README.md`` rather than faked here.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.security.automation_security.submission_guard import GuardCheck

pytestmark = [pytest.mark.security]

ALLOWED_ORIGIN = "http://[REDACTED_PRIVATE_IP]:5173"
DISALLOWED_ORIGIN = "http://attacker.example"

GUARD_CHECK_NAMES: frozenset[str] = frozenset(check.value for check in GuardCheck)

APPLICATION_ID = "application-1"
IDEMPOTENCY_KEY = "idem-key-0001"


# ---------------------------------------------------------------------------
# CORS allowlist
# ---------------------------------------------------------------------------


async def test_preflight_from_an_allowlisted_origin_is_accepted(client: AsyncClient) -> None:
    response = await client.options(
        "/api/jobs",
        headers={"Origin": ALLOWED_ORIGIN, "Access-Control-Request-Method": "GET"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED_ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"
    # The grant must not be a wildcard, and preflight must not unlock extra verbs.
    assert response.headers["access-control-allow-origin"] != "*"
    assert set(response.headers["access-control-allow-methods"].split(", ")) <= {
        "GET",
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
        "OPTIONS",
    }


async def test_preflight_from_an_unknown_origin_is_rejected(client: AsyncClient) -> None:
    response = await client.options(
        "/api/jobs",
        headers={"Origin": DISALLOWED_ORIGIN, "Access-Control-Request-Method": "GET"},
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


async def test_a_simple_request_from_an_unknown_origin_receives_no_cors_grant(
    client: AsyncClient,
) -> None:
    response = await client.get("/api/jobs", headers={"Origin": DISALLOWED_ORIGIN})

    assert "access-control-allow-origin" not in response.headers
    # The request is still answered, but the browser cannot read the response.
    assert response.status_code == 501


async def test_an_error_response_still_carries_cors_headers_for_an_allowed_origin(
    client: AsyncClient,
) -> None:
    """A browser must be able to read a failure, not just a success."""
    response = await client.post(
        f"/api/applications/{APPLICATION_ID}/submit",
        headers={"Origin": ALLOWED_ORIGIN, "Idempotency-Key": IDEMPOTENCY_KEY},
    )

    assert response.status_code == 403
    assert response.headers["access-control-allow-origin"] == ALLOWED_ORIGIN


# ---------------------------------------------------------------------------
# The submission route fails closed
# ---------------------------------------------------------------------------


async def test_submit_denies_without_an_approval_record(client: AsyncClient) -> None:
    response = await client.post(f"/api/applications/{APPLICATION_ID}/submit")

    assert response.status_code == 403
    error = response.json()["error"]
    assert error["code"] == "submission_guard_denied"
    details = set(error["details"])

    # Every fact the server cannot yet resolve is reported as a failed check.
    assert {
        "authenticated_user",
        "application_owner_matches",
        "approval_exists",
        "content_hash_matches",
        "job_and_adapter_valid",
    } <= details


async def test_submit_details_are_restricted_to_guard_check_names(client: AsyncClient) -> None:
    """`details` may list check names only: no free text, no hashes, no ids."""
    response = await client.post(
        f"/api/applications/{APPLICATION_ID}/submit",
        headers={"Idempotency-Key": IDEMPOTENCY_KEY},
    )

    details = set(response.json()["error"]["details"])

    assert details <= GUARD_CHECK_NAMES
    # With a key supplied, that predicate is satisfied and must not be reported.
    assert "idempotency_key_present" not in details


async def test_a_missing_idempotency_key_is_reported_as_a_failed_check(
    client: AsyncClient,
) -> None:
    response = await client.post(f"/api/applications/{APPLICATION_ID}/submit")

    assert "idempotency_key_present" in set(response.json()["error"]["details"])


async def test_a_client_supplied_identity_cannot_satisfy_the_guard(client: AsyncClient) -> None:
    """A payload that claims identity, ownership and approval changes nothing.

    The guard reads only server-resolved facts, so the request body is inert.
    """
    response = await client.post(
        f"/api/applications/{APPLICATION_ID}/submit",
        json={
            "candidate_id": "candidate-a",
            "user_id": "candidate-a",
            "application_owner_id": "candidate-a",
            "approved": True,
            "approval_exists": True,
            "content_hash": "0" * 64,
            "kill_switch_engaged": False,
        },
        headers={"Idempotency-Key": IDEMPOTENCY_KEY, "X-User-Id": "candidate-a"},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "submission_guard_denied"
    details = set(response.json()["error"]["details"])
    assert "authenticated_user" in details
    assert "approval_exists" in details
    assert "application_owner_matches" in details


async def test_the_explicit_request_itself_is_honoured_as_a_predicate(
    client: AsyncClient,
) -> None:
    """The one thing the caller may assert is that it asked to submit."""
    response = await client.post(f"/api/applications/{APPLICATION_ID}/submit")

    assert "explicit_user_submission_action" not in set(
        response.json()["error"]["details"]
    )


async def test_a_denied_submission_carries_the_baseline_security_headers(
    client: AsyncClient,
) -> None:
    response = await client.post(f"/api/applications/{APPLICATION_ID}/submit")

    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


# ---------------------------------------------------------------------------
# No internal detail, no echoed input
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/jobs"),
        ("GET", "/api/matches"),
        ("GET", "/api/profile"),
        ("GET", "/api/resumes"),
        ("GET", "/api/workflows"),
        ("GET", "/api/applications"),
        ("POST", "/api/jobs/discover"),
        ("POST", "/api/admin/workers/pause"),
        ("GET", "/api/does-not-exist"),
    ],
)
async def test_responses_contain_no_internal_detail(
    client: AsyncClient, method: str, path: str
) -> None:
    response = await client.request(method, path)

    body = response.text.lower()
    for forbidden in (
        "traceback",
        "site-packages",
        "sqlalchemy",
        "asyncpg",
        "starlette",
        "/workspace",
        "/home/",
        "secret",
        "api_key",
        "password_hash",
    ):
        assert forbidden not in body, f"{forbidden!r} leaked in {method} {path}"


async def test_submitted_secrets_are_never_echoed_back(client: AsyncClient) -> None:
    """A validation or error response must not repeat what the caller sent."""
    password = "Sup3rSecret-Passw0rd!"
    email = "[REDACTED_PII_EMAIL]"

    response = await client.post("/api/auth/login", json={"email": email, "password": password})

    assert password not in response.text
    assert email not in response.text


async def test_invalid_path_identifiers_do_not_echo_the_attempted_value(
    client: AsyncClient,
) -> None:
    response = await client.get("/api/resumes/'; DROP TABLE users; --")

    assert response.status_code in (400, 404)
    assert "DROP TABLE" not in response.text
