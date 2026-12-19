"""``approval_records``: append-only, hash-bound approval history.

A row is never hard-deleted and its ``approved_content_hash`` is never updated.
Revocation sets ``approval_status = 'revoked'`` and ``revoked_at`` on the
existing row, so the trail shows both the approval and its withdrawal.

The partial unique index ``uq_approval_records_active_per_application`` is the
database-level guarantee that at most one live approval exists per application.
Superseding an older approval happens inside the same transaction that inserts
the new one, so the index can never observe two active rows.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, UTCDateTime, UuidPrimaryKeyMixin

APPROVAL_STATUSES: tuple[str, ...] = ("active", "revoked", "superseded")


class ApprovalRecord(UuidPrimaryKeyMixin, Base):
    """One candidate approval of one exact content hash."""

    __tablename__ = "approval_records"
    __table_args__ = (
        CheckConstraint(
            "approval_status IN ('active', 'revoked', 'superseded')",
            name="approval_status_allowed",
        ),
        CheckConstraint(
            "length(approved_content_hash) = 64", name="approved_content_hash_length"
        ),
        Index("ix_approval_records_application_status", "application_id", "approval_status"),
        Index("ix_approval_records_candidate_id", "candidate_id"),
        Index(
            "uq_approval_records_active_per_application",
            "application_id",
            unique=True,
            postgresql_where=text("approval_status = 'active'"),
            sqlite_where=text("approval_status = 'active'"),
        ),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), nullable=False
    )
    # Must equal the application owner. Asserted in the approval service; it is
    # a second identity column so the audit trail survives a job deletion.
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # SHA-256 of the exact content the candidate approved.
    approved_content_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    approval_status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'active'")
    )
    approved_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, server_default=func.now()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Audit context only, never used for authorization decisions.
    request_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, server_default=func.now()
    )
