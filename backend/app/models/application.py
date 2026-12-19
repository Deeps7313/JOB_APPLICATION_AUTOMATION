"""Application lifecycle: ``applications``, ``application_documents``,
``application_answers``.

``uq_applications_candidate_job`` is duplicate-application protection: one row
per candidate and job, so a second prepare reuses the row instead of creating a
parallel draft that could be submitted twice.

``applications.content_hash`` is the value approval binds to. It is SHA-256 over
the canonical form of the reviewable content and is recalculated on every edit.
The submission guard recomputes it and refuses when it differs from the approved
hash, which is what stops an edited cover letter being submitted under an earlier
approval.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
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

APPLICATION_STATUSES: tuple[str, ...] = (
    "prepared",
    "awaiting_approval",
    "approved",
    "submission_pending",
    "submitted",
    "failed",
    "unknown",
    "rejected",
)
DOCUMENT_TYPES: tuple[str, ...] = ("resume", "cover_letter", "summary", "other")
DOCUMENT_FILE_TYPES: tuple[str, ...] = ("pdf", "docx", "txt", "json")
DOCUMENT_GENERATORS: tuple[str, ...] = ("llm", "candidate", "template")


class Application(UuidPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """One application per candidate and job, carrying the full lifecycle."""

    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("candidate_id", "job_id", name="uq_applications_candidate_job"),
        CheckConstraint(
            "status IN ('prepared', 'awaiting_approval', 'approved', "
            "'submission_pending', 'submitted', 'failed', 'unknown', 'rejected')",
            name="status_allowed",
        ),
        Index("ix_applications_candidate_status", "candidate_id", "status"),
        Index("ix_applications_status", "status"),
        Index("ix_applications_job_id", "job_id"),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # RESTRICT: a job with applications is never silently removed.
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False
    )
    # RESTRICT: the exact resume version this application was prepared against.
    resume_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("resumes.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'prepared'")
    )
    # Structured draft: cover letter, professional summary, screening answers
    # with source_fact_ids. Large documents live in application_documents.
    generated_content: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    # SHA-256 over the canonical reviewable content. Approval binds to this.
    content_hash: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    validation_result: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    # Set only after a verified submission, never on attempt.
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class ApplicationDocument(UuidPrimaryKeyMixin, Base):
    """Versioned generated or candidate-edited artifact of an application."""

    __tablename__ = "application_documents"
    __table_args__ = (
        UniqueConstraint(
            "application_id", "document_type", "version_number", name="uq_application_documents"
        ),
        CheckConstraint(
            "document_type IN ('resume', 'cover_letter', 'summary', 'other')",
            name="document_type_allowed",
        ),
        CheckConstraint("version_number >= 1", name="version_number_positive"),
        CheckConstraint(
            "file_type IN ('pdf', 'docx', 'txt', 'json')",
            name="file_type_allowed",
        ),
        CheckConstraint(
            "generated_by IN ('llm', 'candidate', 'template')",
            name="generated_by_allowed",
        ),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), nullable=False
    )
    document_type: Mapped[str] = mapped_column(String(24), nullable=False)
    version_number: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    file_type: Mapped[str] = mapped_column(String(16), nullable=False)
    file_hash: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    # Hash of the reviewable content; feeds applications.content_hash.
    content_hash: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    generated_by: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'llm'")
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, server_default=func.now()
    )


class ApplicationAnswer(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """One screening question and its generated or candidate-written answer.

    ``answer`` is sensitive: it is never logged and never sent anywhere outside
    the configured generation flow. ``source_fact_ids`` is traceability metadata
    pointing at retrieved resume facts; it does not by itself prove the wording
    is supported, so the validator checks the actual claims.
    """

    __tablename__ = "application_answers"
    __table_args__ = (
        UniqueConstraint("application_id", "order_index", name="uq_application_answers"),
        CheckConstraint("order_index >= 0", name="order_index_non_negative"),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), nullable=False
    )
    order_index: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    source_fact_ids: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list, server_default=text("'[]'")
    )
    # Cleared only by explicit candidate action, never by generation.
    needs_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
