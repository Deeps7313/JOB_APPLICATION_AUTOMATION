"""Shared fixtures for the backend test suite.

Phase 1 has no database-backed feature yet, so nothing here needs a PostgreSQL
server, a network call or a browser: the fixtures only build isolated application
instances and async HTTP clients.

Settings are constructed explicitly rather than read from the environment, so a
developer's local `.env` cannot change what the suite asserts. The `lru_cache`d
settings singleton is cleared around every test because a cached instance is
process-wide state.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, reset_settings_cache
from app.main import create_app

#: Origin the test settings allowlist. The CORS tests assert both directions.
ALLOWED_ORIGIN = "http://localhost:5173"

#: An origin that is not allowlisted, standing in for a hostile site.
DISALLOWED_ORIGIN = "http://attacker.example"


def build_settings(**overrides: object) -> Settings:
    """Build a validated ``Settings`` instance for a test.

    Explicit keyword values take precedence over the environment, so the suite is
    deterministic regardless of what is exported in the developer's shell.
    """
    values: dict[str, object] = {
        "app_env": "test",
        "api_cors_origins": ALLOWED_ORIGIN,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def build_production_settings(**overrides: object) -> Settings:
    """Build a validated ``Settings`` instance that clears the production gate.

    The production validator refuses placeholders and missing secrets, so every
    required value is filled with a harmless test string. They are long enough to
    satisfy the minimum-length checks and are not credentials.
    """
    values: dict[str, object] = {
        "app_env": "production",
        "secret_key": "t" * 48,
        "database_url": (
            "postgresql+asyncpg://jobapply:" + "x" * 24 + "@db.internal:5432/jobapply"
        ),
        "llm_api_key": "k" * 24,
        "data_encryption_key": "e" * 32,
    }
    values.update(overrides)
    return build_settings(**values)


@pytest.fixture(autouse=True)
def _isolate_settings_cache() -> Iterator[None]:
    """Stop the cached settings singleton leaking between tests."""
    reset_settings_cache()
    yield
    reset_settings_cache()


@pytest.fixture(scope="session")
def settings() -> Settings:
    """Default test configuration shared by the session."""
    return build_settings()


@pytest.fixture()
def app(settings: Settings) -> FastAPI:
    """A freshly built application instance, isolated from other tests."""
    return create_app(settings)


@pytest.fixture()
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """Async HTTP client talking to the application in-process.

    No socket is opened: ``ASGITransport`` calls the ASGI app directly, so the
    middleware stack under test is the real one.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
        yield http_client
