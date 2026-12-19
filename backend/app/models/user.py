"""Identity tables: ``users``, ``candidate_profiles``, ``user_preferences``.

There is exactly one identity table. A candidate is a row in ``users`` with
``role = 'candidate'``, which is what makes every ownership check a single join
against the authenticated session's user id: no endpoint accepts a candidate id
from the request body.

No ORM ``relationship()`` is declared anywhere in this package. Async SQLAlchemy
raises on implicit lazy loading, and an accidental lazy load is exactly how a
missing ownership filter reaches production. Services issue explicit, filtered
queries instead.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import (
    Base,
    JSONType,
    SoftDeleteMixin,
    TimestampMixin,
    UTCDateTime,
    UuidPrimaryKeyMixin,
)

USER_ROLES: tuple[str, ...] = ("candidate", "admin")
WORK_MODES: tuple[str, ...] = ("remote", "hybrid", "onsite", "any")


class User(UuidPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Authentication and account record for candidates and administrators."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('candidate', 'admin')", name="role_allowed"),
        CheckConstraint("failed_login_count >= 0", name="failed_login_count_non_negative"),
        Index("ix_users_role", "role"),
    )

    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    # Argon2id PHC string. Never logged and never returned by any endpoint.
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'candidate'")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    mfa_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    failed_login_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class CandidateProfile(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Candidate-confirmed facts. Email and phone are personal data and are
    excluded from logs by the redaction filter in ``app.core.logging``."""

    __tablename__ = "candidate_profiles"
    __table_args__ = (
        CheckConstraint(
            "graduation_year IS NULL OR (graduation_year BETWEEN 1950 AND 2100)",
            name="graduation_year_range",
        ),
        CheckConstraint(
            "experience_years IS NULL OR experience_years >= 0",
            name="experience_years_non_negative",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    full_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    headline: Mapped[str | None] = mapped_column(String(200), nullable=True)
    location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    education_level: Mapped[str | None] = mapped_column(String(64), nullable=True)
    graduation_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    experience_years: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    links: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)


class UserPreferences(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Target roles, locations, work mode and pay floor used by ranking."""

    __tablename__ = "user_preferences"
    __table_args__ = (
        CheckConstraint(
            "work_mode IN ('remote', 'hybrid', 'onsite', 'any')", name="work_mode_allowed"
        ),
        CheckConstraint("min_salary IS NULL OR min_salary >= 0", name="min_salary_non_negative"),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    target_roles: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list, server_default=text("'[]'")
    )
    preferred_locations: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list, server_default=text("'[]'")
    )
    work_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'any'")
    )
    min_salary: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
