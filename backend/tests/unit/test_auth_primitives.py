from __future__ import annotations

import pytest

from app.core.config import Settings
from app.security.auth_primitives import (
    create_csrf_token,
    generate_session_id,
    hash_password,
    password_needs_rehash,
    validate_password_strength,
    verify_csrf_token,
    verify_password,
)

pytestmark = [pytest.mark.unit, pytest.mark.security]


@pytest.fixture()
def settings() -> Settings:
    return Settings(
        app_env="test",
        api_cors_origins="http://localhost:5173",
        argon2_memory_cost=8192,
        argon2_time_cost=2,
        argon2_parallelism=1,
    )


def test_password_hash_round_trip(settings: Settings) -> None:
    password_hash = hash_password("Strong-Passw0rd!", settings)

    assert password_hash.startswith("$argon2id$")
    assert verify_password("Strong-Passw0rd!", password_hash, settings)
    assert not verify_password("Wrong-Passw0rd!", password_hash, settings)


def test_bad_password_hash_and_empty_password_fail_closed(settings: Settings) -> None:
    assert not verify_password("Strong-Passw0rd!", "not-a-phc-hash", settings)
    assert not verify_password("", "$argon2id$invalid", settings)
    assert password_needs_rehash("not-a-phc-hash", settings)


def test_password_policy_rejects_weak_values() -> None:
    assert validate_password_strength("Strong-Passw0rd!")
    assert not validate_password_strength("short")
    assert not validate_password_strength("lowercase-only-password")
    assert not validate_password_strength("ALL-UPPERCASE-123!")


def test_session_and_csrf_tokens_are_session_bound() -> None:
    session_id = generate_session_id()
    secret = "s" * 48
    csrf_token = create_csrf_token(session_id, secret)

    assert len(session_id) >= 40
    assert verify_csrf_token(csrf_token, session_id, secret)
    assert not verify_csrf_token(csrf_token, generate_session_id(), secret)
    assert not verify_csrf_token(csrf_token, session_id, "x" * 48)
