"""``automation_runs``: every submission attempt, successful or not.

``idempotency_key`` is unique, so the same attempt cannot execute twice even if
a client retries the submit call. The partial unique index
``uq_automation_runs_one_active`` prevents two concurrent attempts for one
application.

An ``unknown`` attempt is terminal. Nothing in the system retries it: the guard
refuses to start a new attempt while an outcome is unverified, and the candidate
must confirm the real state first.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import (
    Base,
    JSONType,
    TimestampMixin,
    UTCDateTime,
    UuidPrimaryKeyMixin,
)

ATTEMPT_STATUSES: tuple[str, ...] = (
    "queued",
    "running",
    "awaiting_confirmation",
    "submitted",
    "failed",
    "unknown",
    "cancelled",
)
ACTIVE_ATTEMPT_STATUSES: tuple[str, ...] = ("queued", "running", "awaiting_confirmation")


class AutomationRun(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """One controlled browser automation attempt for one application."""

    __tablename__ = "automation_runs"
    __table_args__ = (
        CheckConstraint(
            "attempt_status IN ('queued', 'running', 'awaiting_confirmation', "
            "'submitted', 'failed', 'unknown', 'cancelled')",
            name="attempt_status_allowed",
        ),
        Index("ix_automation_runs_application_id", "application_id"),
        Index(
            "uq_automation_runs_one_active",
            "application_id",
            unique=True,
            postgresql_where=text(
                "attempt_status IN ('queued', 'running', 'awaiting_confirmation')"
            ),
            sqlite_where=text(
                "attempt_status IN ('queued', 'running', 'awaiting_confirmation')"
            ),
        ),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), nullable=False
    )
    # Client-supplied per attempt. UNIQUE: the same attempt never runs twice.
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    adapter: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt_status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'queued'")
    )
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # What proved the outcome: confirmation text, screenshot reference, target
    # URL. Contains no credentials and no session identifiers.
    verification_evidence: Mapped[dict[str, Any] | None] = mapped_column(
        JSONType, nullable=True
    )
    # Stable machine code, never a raw traceback.
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
