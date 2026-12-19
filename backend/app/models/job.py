"""Jobs and matching: ``jobs``, ``job_skills``, ``job_matches``.

``jobs.description`` is untrusted input. It is stored verbatim as data and is
never interpreted as an instruction: the prompt guard treats everything that
came from a posting as content, not as a directive (security boundary 04).

Eligibility and the match score are separate columns on purpose. Eligibility is
a rule-based decision that runs first; the score only ranks jobs that survive
it. Collapsing the two into one opaque number is the failure mode this schema
exists to prevent.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import (
    Base,
    CreatedAtMixin,
    JSONType,
    TimestampMixin,
    UTCDateTime,
    UuidPrimaryKeyMixin,
)

JOB_SOURCES: tuple[str, ...] = (
    "greenhouse",
    "lever",
    "ashby",
    "workable",
    "company_career_page",
    "user_url",
    "user_paste",
    "manual",
)
JOB_WORK_MODES: tuple[str, ...] = ("remote", "hybrid", "onsite", "unknown")
JOB_STATUSES: tuple[str, ...] = ("active", "closed", "expired", "unknown")
REQUIREMENT_TYPES: tuple[str, ...] = ("required", "preferred")
ELIGIBILITY_RESULTS: tuple[str, ...] = ("eligible", "not_eligible", "needs_review")


class Job(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Normalized job posting. The original title and description are preserved."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(
            "source IN ('greenhouse', 'lever', 'ashby', 'workable', "
            "'company_career_page', 'user_url', 'user_paste', 'manual')",
            name="source_allowed",
        ),
        CheckConstraint(
            "work_mode IS NULL OR work_mode IN ('remote', 'hybrid', 'onsite', 'unknown')",
            name="work_mode_allowed",
        ),
        CheckConstraint(
            "status IN ('active', 'closed', 'expired', 'unknown')",
            name="status_allowed",
        ),
        # The primary duplicate guard. Built from source, source job id,
        # canonical URL, company, normalized title and location.
        UniqueConstraint("dedupe_key", name="uq_jobs_dedupe_key"),
        # NULLs are distinct in PostgreSQL, so manually imported jobs with no
        # source id never collide with each other.
        UniqueConstraint("source", "source_job_id", name="uq_jobs_source_source_job_id"),
        Index("ix_jobs_company_normalized_title", "company_name", "normalized_title"),
        Index("ix_jobs_status", "status"),
        Index("ix_jobs_deadline_at", "deadline_at"),
    )

    source: Mapped[str] = mapped_column(String(32), nullable=False)
    source_job_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Scheme-checked http/https. Also the input to the automation allowlist.
    canonical_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Original title, preserved verbatim and never overwritten by normalization.
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    normalized_title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    work_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)
    employment_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    seniority: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Raw posting text. Untrusted content: data, never an instruction.
    description: Mapped[str] = mapped_column(Text, nullable=False)
    description_hash: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    dedupe_key: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    posted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    deadline_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'active'")
    )
    first_seen_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, server_default=func.now()
    )


class JobSkill(UuidPrimaryKeyMixin, CreatedAtMixin, Base):
    """A skill requirement as written in the posting, plus its resolution.

    ``is_mandatory`` is set only for explicitly mandatory wording and drives
    eligibility. Everything else is a ranking signal.
    """

    __tablename__ = "job_skills"
    __table_args__ = (
        UniqueConstraint("job_id", "raw_text", "requirement_type", name="uq_job_skills"),
        CheckConstraint(
            "requirement_type IN ('required', 'preferred')",
            name="requirement_type_allowed",
        ),
        Index("ix_job_skills_job_id", "job_id"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    # NULL when the requirement wording could not be resolved to the catalogue.
    skill_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("skills.id", ondelete="SET NULL"), nullable=True
    )
    raw_text: Mapped[str] = mapped_column(String(120), nullable=False)
    requirement_type: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'required'")
    )
    is_mandatory: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )


class JobMatch(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Current eligibility decision and ranking score for one candidate/job pair."""

    __tablename__ = "job_matches"
    __table_args__ = (
        UniqueConstraint("candidate_id", "job_id", name="uq_job_matches_candidate_job"),
        CheckConstraint(
            "eligibility IN ('eligible', 'not_eligible', 'needs_review')",
            name="eligibility_allowed",
        ),
        CheckConstraint(
            "match_score IS NULL OR (match_score >= 0 AND match_score <= 100)",
            name="match_score_range",
        ),
        Index("ix_job_matches_candidate_score", "candidate_id", "match_score"),
        Index("ix_job_matches_job_id", "job_id"),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    # Which resume version produced this evaluation.
    resume_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True
    )
    eligibility: Mapped[str] = mapped_column(String(16), nullable=False)
    # Per-rule outcomes, each with the posting text that triggered it.
    eligibility_reasons: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    # NULL when the job was not scored, e.g. it failed eligibility.
    match_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    # {skills, semantic, education, experience, preferences}, each 0-100.
    component_scores: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    explanation: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    # Weight/version tag so a score change is always explainable.
    scoring_version: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default=text("'v1'")
    )
    computed_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, server_default=func.now()
    )
