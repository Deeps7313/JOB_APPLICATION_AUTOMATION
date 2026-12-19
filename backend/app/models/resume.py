"""``resumes``: versioned resume metadata.

The document bytes live in private encrypted storage. This row holds only the
opaque storage key, the integrity hash and the processing state. ``storage_key``
is never derived from the uploaded filename, so a crafted filename cannot steer
a write path.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import (
    Base,
    JSONType,
    SoftDeleteMixin,
    TimestampMixin,
    UuidPrimaryKeyMixin,
)

RESUME_FILE_TYPES: tuple[str, ...] = ("pdf", "docx")
RESUME_PROCESSING_STATUSES: tuple[str, ...] = (
    "uploaded",
    "scanned",
    "parsed",
    "verified",
    "failed",
)


class Resume(UuidPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """One immutable version of a candidate's resume."""

    __tablename__ = "resumes"
    __table_args__ = (
        UniqueConstraint("candidate_id", "version_number", name="uq_resumes_candidate_version"),
        CheckConstraint("version_number >= 1", name="version_number_positive"),
        CheckConstraint("file_type IN ('pdf', 'docx')", name="file_type_allowed"),
        CheckConstraint("file_size_bytes > 0", name="file_size_bytes_positive"),
        CheckConstraint(
            "processing_status IN ('uploaded', 'scanned', 'parsed', 'verified', 'failed')",
            name="processing_status_allowed",
        ),
        Index("ix_resumes_candidate_current", "candidate_id", "is_current"),
        Index("ix_resumes_file_hash", "file_hash"),
        # The database, not application code, guarantees a single authoritative
        # version per candidate. Soft-deleted rows are excluded so a replacement
        # upload can become current while the old row stays for audit.
        Index(
            "uq_resumes_one_current",
            "candidate_id",
            unique=True,
            postgresql_where=text("is_current AND deleted_at IS NULL"),
            sqlite_where=text("is_current = 1 AND deleted_at IS NULL"),
        ),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    # Random opaque key, e.g. resumes/<uuid>/<random>. Never the original name.
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    # Sanitized display name only. Never used to build a filesystem path.
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_type: Mapped[str] = mapped_column(String(8), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    # SHA-256 of the plaintext bytes, used for duplicate detection.
    file_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    processing_status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'uploaded'")
    )
    # Provisional extraction output. Not authoritative until the candidate
    # confirms it, so generation may not cite facts sourced only from here.
    extracted_profile: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
