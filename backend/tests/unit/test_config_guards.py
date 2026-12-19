"""Tests for configuration guards.

Unsafe configuration must fail at startup, not at request time. Every case here
is a value that would silently weaken a security control if it were accepted:
wildcard CORS, a non-PostgreSQL DSN, or a production instance running with
placeholder credentials.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings

pytestmark = [pytest.mark.unit, pytest.mark.security]

ALLOWED_ORIGIN = "http://localhost:5173"

#: A value that satisfies the length rule but is still a placeholder marker.
PLACEHOLDER_SECRET = "REPLACE_ME" * 5

#: A realistic secret value used only to build a valid production instance.
LONG_SECRET = "a" * 48


def build(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "app_env": "test",
        "api_cors_origins": ALLOWED_ORIGIN,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# CORS allowlist
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "http://*.example.com",
        "https://*.example.com",
        "ftp://example.com",
        "example.com",
        "http://example.com:notaport",
        " ",
    ],
)
def test_wildcard_or_malformed_origin_is_rejected(origin: str) -> None:
    """Credentialed requests plus a wildcard origin would expose authenticated data."""
    with pytest.raises(ValidationError):
        build(api_cors_origins=origin)


def test_origin_list_is_split_and_trimmed() -> None:
    settings = build(api_cors_origins="http://localhost:5173, https://app.example.com")

    assert settings.cors_origins == ["http://localhost:5173", "https://app.example.com"]


def test_one_bad_origin_among_good_ones_still_fails() -> None:
    with pytest.raises(ValidationError):
        build(api_cors_origins="http://localhost:5173,*")


# ---------------------------------------------------------------------------
# Database DSN
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "dsn",
    [
        "sqlite:///./test.db",
        "postgresql://user:pass@db:5432/jobapply",
        "mysql+asyncmy://user:pass@db:3306/jobapply",
        "",
    ],
)
def test_database_url_must_use_postgres_with_an_async_driver(dsn: str) -> None:
    with pytest.raises(ValidationError):
        build(database_url=dsn)


def test_valid_async_postgres_dsns_are_accepted() -> None:
    for dsn in (
        "postgresql+asyncpg://jobapply:pw@db:5432/jobapply",
        "postgresql+psycopg://jobapply:pw@db:5432/jobapply",
    ):
        assert build(database_url=dsn).database_url == dsn


# ---------------------------------------------------------------------------
# Production hardening
# ---------------------------------------------------------------------------


def test_production_refuses_to_start_without_real_secrets() -> None:
    with pytest.raises(ValidationError) as excinfo:
        build(app_env="production")

    message = str(excinfo.value)
    # The message names the offending variable and never echoes a value.
    assert "secret_key" in message


def test_production_refuses_a_placeholder_secret() -> None:
    with pytest.raises(ValidationError):
        build(app_env="production", secret_key=PLACEHOLDER_SECRET)


def test_production_refuses_a_short_secret() -> None:
    with pytest.raises(ValidationError):
        build(app_env="production", secret_key="a" * 8)


def test_production_refuses_debug_mode() -> None:
    with pytest.raises(ValidationError):
        build(app_env="production", app_debug=True, secret_key=LONG_SECRET)


def test_production_refuses_an_insecure_session_cookie() -> None:
    with pytest.raises(ValidationError):
        build(app_env="production", session_cookie_secure=False, secret_key=LONG_SECRET)


def test_production_refuses_samesite_none() -> None:
    with pytest.raises(ValidationError):
        build(app_env="production", session_cookie_samesite="none", secret_key=LONG_SECRET)


def test_production_refuses_a_placeholder_database_credential() -> None:
    with pytest.raises(ValidationError):
        build(
            app_env="production",
            secret_key=LONG_SECRET,
            llm_api_key="placeholder",
            data_encryption_key="placeholder",
        )


# ---------------------------------------------------------------------------
# Safe defaults
# ---------------------------------------------------------------------------


def test_automation_is_disabled_by_default() -> None:
    """Browser execution must be opt-in, never on by accident."""
    assert build().automation_enabled is False


def test_kill_switch_is_disengaged_by_default() -> None:
    assert build().kill_switch_enabled is False


def test_automation_allowlist_is_normalised() -> None:
    settings = build(automation_domain_allowlist="Boards.Greenhouse.io , jobs.lever.co")

    assert settings.automation_allowlist == ["boards.greenhouse.io", "jobs.lever.co"]


def test_docs_are_enabled_outside_production_and_disabled_inside() -> None:
    assert build().docs_enabled is True
    # A valid production instance cannot be built without real secrets, so the
    # derived property is checked on an unvalidated copy: it depends on app_env only.
    production = Settings.model_construct(app_env="production")

    assert production.is_production is True
    assert production.docs_enabled is False


# ---------------------------------------------------------------------------
# Secret handling
# ---------------------------------------------------------------------------


def test_secrets_do_not_appear_in_repr_or_str() -> None:
    secret = "a-real-api-key-value"
    settings = build(llm_api_key=secret)

    assert secret not in repr(settings)
    assert secret not in str(settings.llm_api_key)
    assert settings.llm_api_key.get_secret_value() == secret


# ---------------------------------------------------------------------------
# Log level and payload limits
# ---------------------------------------------------------------------------


def test_log_level_is_normalised_and_validated() -> None:
    assert build(log_level="debug").log_level == "DEBUG"
    with pytest.raises(ValidationError):
        build(log_level="verbose")


def test_upload_limit_above_the_supported_ceiling_is_rejected() -> None:
    with pytest.raises(ValidationError):
        build(max_upload_bytes=65 * 1_048_576)


def test_out_of_range_ports_are_rejected() -> None:
    with pytest.raises(ValidationError):
        build(api_port=0)
    with pytest.raises(ValidationError):
        build(api_port=70_000)
