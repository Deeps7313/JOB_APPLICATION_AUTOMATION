"""Layered, typed configuration for the JobApply AI backend.

All settings come from the environment (or a local `.env` that is git-ignored).
Secrets are held in ``SecretStr`` so they cannot be interpolated into logs, error
messages or ``repr`` output by accident. Production mode fails fast when a
required secret is missing rather than starting with a placeholder.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]
LLMProviderName = Literal["gemini", "openai", "ollama"]
SameSite = Literal["lax", "strict", "none"]

_PLACEHOLDER_MARKERS = ("REPLACE_ME", "changeme", "CHANGE_ME")
_MIN_SECRET_LENGTH = 32
_ORIGIN_PATTERN = re.compile(r"^https?://[A-Za-z0-9._\-]+(:\d{1,5})?$")
_LOG_LEVELS = frozenset({"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"})


class Settings(BaseSettings):
    """Runtime configuration.

    Loading order: process environment, then `backend/.env`, then `../.env`.
    Unknown keys are ignored so a shared `.env` can carry frontend variables.
    """

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- application -------------------------------------------------------
    app_name: str = "JobApply AI"
    app_env: Environment = "development"
    app_debug: bool = False
    log_level: str = "INFO"

    # --- HTTP --------------------------------------------------------------
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    api_cors_origins: str = "http://127.0.0.1:5173"
    max_request_bytes: int = Field(default=1_048_576, ge=1024)
    max_upload_bytes: int = Field(default=5_242_880, ge=1024)

    # --- PostgreSQL --------------------------------------------------------
    database_url: str = (
        "postgresql+asyncpg://jobapply:REPLACE_ME@127.0.0.1:5432/jobapply"
    )
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_echo: bool = False

    # --- ChromaDB (internal network only) ----------------------------------
    chroma_host: str = "127.0.0.1"
    chroma_port: int = Field(default=8001, ge=1, le=65535)
    chroma_collection_prefix: str = "candidate"

    # --- sessions and passwords (used from Phase 2) ------------------------
    secret_key: SecretStr = SecretStr("")
    session_cookie_name: str = "jobapply_session"
    session_ttl_minutes: int = Field(default=60, ge=5, le=1440)
    session_cookie_secure: bool = True
    session_cookie_samesite: SameSite = "lax"
    # Not a secret: the identifier of the Argon2id PHC scheme. S105 is a false
    # positive triggered by the field name.
    password_hash_scheme: Literal["argon2id"] = "argon2id"  # noqa: S105
    argon2_time_cost: int = Field(default=3, ge=1, le=10)
    argon2_memory_cost: int = Field(default=65536, ge=8192, le=1_048_576)
    argon2_parallelism: int = Field(default=4, ge=1, le=16)

    # --- private storage ---------------------------------------------------
    resume_storage_dir: str = "/data/resumes"
    generated_storage_dir: str = "/data/generated"
    data_encryption_key: SecretStr = SecretStr("")

    # --- LLM provider (server-side only, used from Phase 7) ----------------
    llm_provider: LLMProviderName = "gemini"
    llm_model: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_timeout_seconds: int = Field(default=60, ge=5, le=600)
    llm_max_output_tokens: int = Field(default=2048, ge=64, le=32768)
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # --- workflow tuning ---------------------------------------------------
    match_threshold: float = Field(default=60.0, ge=0.0, le=100.0)
    max_generation_attempts: int = Field(default=2, ge=1, le=5)

    # --- browser automation (Phase 11) -------------------------------------
    automation_enabled: bool = False
    automation_headless: bool = True
    automation_domain_allowlist: str = (
        "boards.greenhouse.io,jobs.lever.co,jobs.ashbyhq.com,apply.workable.com"
    )

    # --- incident response (Phase 12) --------------------------------------
    kill_switch_enabled: bool = False

    # ----------------------------------------------------------------------
    # Validators
    # ----------------------------------------------------------------------
    @field_validator("log_level")
    @classmethod
    def _normalize_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in _LOG_LEVELS:
            raise ValueError("log_level must be one of " + ", ".join(sorted(_LOG_LEVELS)))
        return normalized

    @field_validator("api_cors_origins")
    @classmethod
    def _validate_origins(cls, value: str) -> str:
        """Reject wildcards and malformed origins at startup, not at request time.

        Credentialed requests plus a wildcard origin would let any site read
        authenticated responses, so `*` is never accepted here.
        """
        origins = [item.strip() for item in value.split(",") if item.strip()]
        if not origins:
            raise ValueError("api_cors_origins must list at least one origin")
        for origin in origins:
            if origin == "*" or "*" in origin:
                raise ValueError("api_cors_origins must not contain a wildcard origin")
            if not _ORIGIN_PATTERN.match(origin):
                raise ValueError(f"api_cors_origins contains a malformed origin: {origin!r}")
        return ",".join(origins)

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        if not value.startswith(("postgresql+asyncpg://", "postgresql+psycopg://")):
            raise ValueError("database_url must be a PostgreSQL DSN with an async driver")
        return value

    @model_validator(mode="after")
    def _validate_consistency(self) -> Settings:
        if self.max_upload_bytes > 64 * 1_048_576:
            raise ValueError("max_upload_bytes above 64 MiB is not supported")

        if self.app_env == "production":
            self._require_production_secrets()
        elif self.secret_key.get_secret_value() and (
            len(self.secret_key.get_secret_value()) < _MIN_SECRET_LENGTH
        ):
            raise ValueError(f"secret_key must be at least {_MIN_SECRET_LENGTH} characters")
        return self

    def _require_production_secrets(self) -> None:
        """Fail closed when production starts with placeholder or missing secrets.

        Messages name the offending variable but never echo its value.
        """
        if self.app_debug:
            raise ValueError("app_debug must be false in production")
        if not self.session_cookie_secure:
            raise ValueError("session_cookie_secure must be true in production")
        if self.session_cookie_samesite == "none":
            raise ValueError("session_cookie_samesite must not be 'none' in production")

        secret = self.secret_key.get_secret_value()
        if not secret or len(secret) < _MIN_SECRET_LENGTH:
            raise ValueError(
                f"secret_key must be set to at least {_MIN_SECRET_LENGTH} characters in production"
            )
        if any(marker in secret for marker in _PLACEHOLDER_MARKERS):
            raise ValueError("secret_key still contains a placeholder value")
        if any(marker in self.database_url for marker in _PLACEHOLDER_MARKERS):
            raise ValueError("database_url still contains a placeholder credential")
        if not self.llm_api_key.get_secret_value():
            raise ValueError("llm_api_key must be set in production")
        if not self.data_encryption_key.get_secret_value():
            raise ValueError("data_encryption_key must be set in production")

    # ----------------------------------------------------------------------
    # Derived values
    # ----------------------------------------------------------------------
    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def cors_origins(self) -> list[str]:
        """Allowlisted origins as a list. Validated by `_validate_origins`."""
        return [item.strip() for item in self.api_cors_origins.split(",") if item.strip()]

    @property
    def automation_allowlist(self) -> list[str]:
        """Hostnames the browser worker may navigate to."""
        return [
            host.strip().lower()
            for host in self.automation_domain_allowlist.split(",")
            if host.strip()
        ]

    @property
    def docs_enabled(self) -> bool:
        """Interactive API docs are disabled in production to reduce surface."""
        return not self.is_production


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton.

    Cached so the environment is parsed once. Tests that need a different
    configuration call `get_settings.cache_clear()` first.
    """
    return Settings()


def reset_settings_cache() -> None:
    """Clear the cached settings (used by tests and by config reload tooling)."""
    get_settings.cache_clear()
