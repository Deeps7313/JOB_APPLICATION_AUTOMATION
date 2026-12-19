"""Skill vocabulary: ``skills`` and ``candidate_skills``.

``candidate_skills.is_verified`` is the gate that matters: only candidate
confirmed skills may support a generated claim. An LLM-suggested skill is
recorded with ``source = 'llm_suggested'`` and ``is_verified = false``, and the
generation validator refuses to cite it.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, CreatedAtMixin, TimestampMixin, UuidPrimaryKeyMixin

PROFICIENCY_LEVELS: tuple[str, ...] = ("beginner", "intermediate", "advanced", "expert")
SKILL_SOURCES: tuple[str, ...] = ("resume", "self_reported", "llm_suggested")


class Skill(UuidPrimaryKeyMixin, CreatedAtMixin, Base):
    """Standardized skill catalogue."""

    __tablename__ = "skills"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    # Lowercased, punctuation-stripped. Unique so "scikit-learn" and
    # "Scikit Learn" cannot become two catalogue entries.
    normalized_name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)


class CandidateSkill(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """Candidate to skill mapping with provenance."""

    __tablename__ = "candidate_skills"
    __table_args__ = (
        UniqueConstraint("candidate_id", "skill_id", name="uq_candidate_skills"),
        CheckConstraint(
            "proficiency IS NULL OR proficiency IN "
            "('beginner', 'intermediate', 'advanced', 'expert')",
            name="proficiency_allowed",
        ),
        CheckConstraint(
            "years_experience IS NULL OR years_experience >= 0",
            name="years_experience_non_negative",
        ),
        CheckConstraint(
            "source IN ('resume', 'self_reported', 'llm_suggested')",
            name="source_allowed",
        ),
        Index("ix_candidate_skills_skill_id", "skill_id"),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("skills.id", ondelete="RESTRICT"), nullable=False
    )
    proficiency: Mapped[str | None] = mapped_column(String(16), nullable=True)
    years_experience: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'resume'")
    )
    # Only candidate-confirmed skills may support generated claims.
    is_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
