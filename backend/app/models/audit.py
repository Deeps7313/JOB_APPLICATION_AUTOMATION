"""``audit_logs``: append-only security and business activity trail.

No endpoint writes here directly and the application exposes no UPDATE or DELETE
path. Rows are appended by the audit logger called from services, so a security
event is recorded in the same transaction as the state change it describes.

Never written here: resume text, screening answers, passwords, session
identifiers, LLM API keys, browser cookies. ``details`` carries non-sensitive
context only.

The column is named ``details`` rather than ``metadata`` because ``metadata`` is
reserved on SQLAlchemy declarative classes.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, JSONType, UTCDateTime, UuidPrimaryKeyMixin

AUDIT_OUTCOMES: tuple[str, ...] = ("success", "failure", "denied")
AUDIT_ACTOR_ROLES: tuple[str, ...] = ("candidate", "admin", "worker", "system")


class AuditLog(UuidPrimaryKeyMixin, Base):
    """One recorded security-relevant event."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('success', 'failure', 'denied')", name="outcome_allowed"
        ),
        CheckConstraint(
            "actor_role IS NULL OR actor_role IN ('candidate', 'admin', 'worker', 'system')",
            name="actor_role_allowed",
        ),
        Index("ix_audit_logs_created_at", "created_at"),
        Index("ix_audit_logs_actor_created", "actor_user_id", "created_at"),
        Index("ix_audit_logs_entity", "entity_type", "entity_id"),
        Index("ix_audit_logs_action_created", "action", "created_at"),
    )

    # NULL for system actors and for users that have since been deleted.
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_role: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # Dotted verb, e.g. resume.upload, application.approve, submission.denied.
    action: Mapped[str | None] = mapped_column(String(64), nullable=True)
    entity_type: Mapped[str | None] = mapped_column(String(48), nullable=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    # Request id propagated through services and workers.
    correlation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    outcome: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'success'")
    )
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, server_default=func.now()
    )
