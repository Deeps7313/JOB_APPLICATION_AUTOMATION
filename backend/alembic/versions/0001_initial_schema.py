"""Initial schema: the 16 tables of docs/database_design.md.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2025-01-01 00:00:00+00:00

Frozen baseline. Tables are created in foreign-key dependency order and dropped
in reverse. Every constraint is named explicitly so a future migration can alter
or drop it without guessing, and the names match SQLAlchemy's metadata naming
convention so the parity test can compare the two.

The three partial unique indexes are the database-level safety net:

- ``uq_resumes_one_current`` — one authoritative resume version per candidate.
- ``uq_approval_records_active_per_application`` — one live approval per
  application, so a stale approval cannot coexist with a newer one.
- ``uq_automation_runs_one_active`` — no two concurrent submission attempts.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

UTC = sa.DateTime(timezone=True)
ID_DEFAULT = sa.text("gen_random_uuid()")
NOW = sa.text("now()")
JSONB = postgresql.JSONB(astext_type=sa.Text())


def _id_column() -> sa.Column:
    return sa.Column("id", sa.Uuid(as_uuid=True), server_default=ID_DEFAULT, nullable=False)


def _created_at() -> sa.Column:
    return sa.Column("created_at", UTC, server_default=NOW, nullable=False)


def _updated_at() -> sa.Column:
    return sa.Column("updated_at", UTC, server_default=NOW, nullable=False)


def upgrade() -> None:
    # ---------------------------------------------------------------- identity
    op.create_table(
        "users",
        _id_column(),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=16), server_default=sa.text("'candidate'"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("mfa_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("failed_login_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("locked_until", UTC, nullable=True),
        sa.Column("last_login_at", UTC, nullable=True),
        _created_at(),
        _updated_at(),
        sa.Column("deleted_at", UTC, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint("role IN ('candidate', 'admin')", name=op.f("ck_users_role_allowed")),
        sa.CheckConstraint(
            "failed_login_count >= 0", name=op.f("ck_users_failed_login_count_non_negative")
        ),
    )
    op.create_index("ix_users_role", "users", ["role"], unique=False)

    op.create_table(
        "candidate_profiles",
        _id_column(),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=True),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("headline", sa.String(length=200), nullable=True),
        sa.Column("location", sa.String(length=120), nullable=True),
        sa.Column("education_level", sa.String(length=64), nullable=True),
        sa.Column("graduation_year", sa.SmallInteger(), nullable=True),
        sa.Column("experience_years", sa.Numeric(precision=4, scale=1), nullable=True),
        sa.Column("links", JSONB, nullable=True),
        _created_at(),
        _updated_at(),
        sa.PrimaryKeyConstraint("id", name="pk_candidate_profiles"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_candidate_profiles_user_id_users",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("user_id", name="uq_candidate_profiles_user_id"),
        sa.CheckConstraint(
            "graduation_year IS NULL OR (graduation_year BETWEEN 1950 AND 2100)",
            name=op.f("ck_candidate_profiles_graduation_year_range"),
        ),
        sa.CheckConstraint(
            "experience_years IS NULL OR experience_years >= 0",
            name=op.f("ck_candidate_profiles_experience_years_non_negative"),
        ),
    )

    op.create_table(
        "user_preferences",
        _id_column(),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("target_roles", JSONB, server_default=sa.text("'[]'"), nullable=False),
        sa.Column("preferred_locations", JSONB, server_default=sa.text("'[]'"), nullable=False),
        sa.Column("work_mode", sa.String(length=16), server_default=sa.text("'any'"), nullable=False),
        sa.Column("min_salary", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=True),
        _created_at(),
        _updated_at(),
        sa.PrimaryKeyConstraint("id", name="pk_user_preferences"),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["users.id"],
            name="fk_user_preferences_candidate_id_users",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("candidate_id", name="uq_user_preferences_candidate_id"),
        sa.CheckConstraint(
            "work_mode IN ('remote', 'hybrid', 'onsite', 'any')",
            name=op.f("ck_user_preferences_work_mode_allowed"),
        ),
        sa.CheckConstraint(
            "min_salary IS NULL OR min_salary >= 0",
            name=op.f("ck_user_preferences_min_salary_non_negative"),
        ),
    )

    # ------------------------------------------------------------------ resume
    op.create_table(
        "resumes",
        _id_column(),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("file_type", sa.String(length=8), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("file_hash", sa.CHAR(length=64), nullable=False),
        sa.Column(
            "processing_status",
            sa.String(length=16),
            server_default=sa.text("'uploaded'"),
            nullable=False,
        ),
        sa.Column("extracted_profile", JSONB, nullable=True),
        sa.Column("is_current", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        _created_at(),
        _updated_at(),
        sa.Column("deleted_at", UTC, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_resumes"),
        sa.ForeignKeyConstraint(
            ["candidate_id"], ["users.id"], name="fk_resumes_candidate_id_users", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("storage_key", name="uq_resumes_storage_key"),
        sa.UniqueConstraint(
            "candidate_id", "version_number", name="uq_resumes_candidate_version"
        ),
        sa.CheckConstraint("version_number >= 1", name=op.f("ck_resumes_version_number_positive")),
        sa.CheckConstraint("file_type IN ('pdf', 'docx')", name=op.f("ck_resumes_file_type_allowed")),
        sa.CheckConstraint("file_size_bytes > 0", name=op.f("ck_resumes_file_size_bytes_positive")),
        sa.CheckConstraint(
            "processing_status IN ('uploaded', 'scanned', 'parsed', 'verified', 'failed')",
            name=op.f("ck_resumes_processing_status_allowed"),
        ),
    )
    op.create_index("ix_resumes_candidate_current", "resumes", ["candidate_id", "is_current"])
    op.create_index("ix_resumes_file_hash", "resumes", ["file_hash"])
    op.create_index(
        "uq_resumes_one_current",
        "resumes",
        ["candidate_id"],
        unique=True,
        postgresql_where=sa.text("is_current AND deleted_at IS NULL"),
    )

    # ------------------------------------------------------------------ skills
    op.create_table(
        "skills",
        _id_column(),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("normalized_name", sa.String(length=100), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name="pk_skills"),
        sa.UniqueConstraint("normalized_name", name="uq_skills_normalized_name"),
    )

    op.create_table(
        "candidate_skills",
        _id_column(),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("skill_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("proficiency", sa.String(length=16), nullable=True),
        sa.Column("years_experience", sa.Numeric(precision=4, scale=1), nullable=True),
        sa.Column("source", sa.String(length=16), server_default=sa.text("'resume'"), nullable=False),
        sa.Column("is_verified", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        _created_at(),
        _updated_at(),
        sa.PrimaryKeyConstraint("id", name="pk_candidate_skills"),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["users.id"],
            name="fk_candidate_skills_candidate_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skills.id"],
            name="fk_candidate_skills_skill_id_skills",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("candidate_id", "skill_id", name="uq_candidate_skills"),
        sa.CheckConstraint(
            "proficiency IS NULL OR proficiency IN "
            "('beginner', 'intermediate', 'advanced', 'expert')",
            name=op.f("ck_candidate_skills_proficiency_allowed"),
        ),
        sa.CheckConstraint(
            "years_experience IS NULL OR years_experience >= 0",
            name=op.f("ck_candidate_skills_years_experience_non_negative"),
        ),
        sa.CheckConstraint(
            "source IN ('resume', 'self_reported', 'llm_suggested')",
            name=op.f("ck_candidate_skills_source_allowed"),
        ),
    )
    op.create_index("ix_candidate_skills_skill_id", "candidate_skills", ["skill_id"])

    # -------------------------------------------------------------------- jobs
    op.create_table(
        "jobs",
        _id_column(),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("source_job_id", sa.String(length=255), nullable=True),
        sa.Column("canonical_url", sa.String(length=1024), nullable=True),
        sa.Column("company_name", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("normalized_title", sa.String(length=300), nullable=True),
        sa.Column("location", sa.String(length=200), nullable=True),
        sa.Column("work_mode", sa.String(length=16), nullable=True),
        sa.Column("employment_type", sa.String(length=32), nullable=True),
        sa.Column("seniority", sa.String(length=32), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("description_hash", sa.CHAR(length=64), nullable=True),
        sa.Column("dedupe_key", sa.CHAR(length=64), nullable=False),
        sa.Column("posted_at", UTC, nullable=True),
        sa.Column("deadline_at", UTC, nullable=True),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'active'"), nullable=False),
        sa.Column("first_seen_at", UTC, server_default=NOW, nullable=False),
        sa.Column("last_seen_at", UTC, server_default=NOW, nullable=False),
        _created_at(),
        _updated_at(),
        sa.PrimaryKeyConstraint("id", name="pk_jobs"),
        sa.UniqueConstraint("dedupe_key", name="uq_jobs_dedupe_key"),
        sa.UniqueConstraint("source", "source_job_id", name="uq_jobs_source_source_job_id"),
        sa.CheckConstraint(
            "source IN ('greenhouse', 'lever', 'ashby', 'workable', "
            "'company_career_page', 'user_url', 'user_paste', 'manual')",
            name=op.f("ck_jobs_source_allowed"),
        ),
        sa.CheckConstraint(
            "work_mode IS NULL OR work_mode IN ('remote', 'hybrid', 'onsite', 'unknown')",
            name=op.f("ck_jobs_work_mode_allowed"),
        ),
        sa.CheckConstraint(
            "status IN ('active', 'closed', 'expired', 'unknown')",
            name=op.f("ck_jobs_status_allowed"),
        ),
    )
    op.create_index(
        "ix_jobs_company_normalized_title", "jobs", ["company_name", "normalized_title"]
    )
    op.create_index("ix_jobs_status", "jobs", ["status"])
    op.create_index("ix_jobs_deadline_at", "jobs", ["deadline_at"])

    op.create_table(
        "job_skills",
        _id_column(),
        sa.Column("job_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("skill_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("raw_text", sa.String(length=120), nullable=False),
        sa.Column(
            "requirement_type",
            sa.String(length=16),
            server_default=sa.text("'required'"),
            nullable=False,
        ),
        sa.Column("is_mandatory", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name="pk_job_skills"),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name="fk_job_skills_job_id_jobs", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"], ["skills.id"], name="fk_job_skills_skill_id_skills", ondelete="SET NULL"
        ),
        sa.UniqueConstraint("job_id", "raw_text", "requirement_type", name="uq_job_skills"),
        sa.CheckConstraint(
            "requirement_type IN ('required', 'preferred')",
            name=op.f("ck_job_skills_requirement_type_allowed"),
        ),
    )
    op.create_index("ix_job_skills_job_id", "job_skills", ["job_id"])

    # ----------------------------------------------------------------- matches
    op.create_table(
        "job_matches",
        _id_column(),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("job_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("resume_version_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("eligibility", sa.String(length=16), nullable=False),
        sa.Column("eligibility_reasons", JSONB, nullable=True),
        sa.Column("match_score", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("component_scores", JSONB, nullable=True),
        sa.Column("explanation", JSONB, nullable=True),
        sa.Column("scoring_version", sa.String(length=32), server_default=sa.text("'v1'"), nullable=False),
        sa.Column("computed_at", UTC, server_default=NOW, nullable=False),
        _created_at(),
        _updated_at(),
        sa.PrimaryKeyConstraint("id", name="pk_job_matches"),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["users.id"],
            name="fk_job_matches_candidate_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name="fk_job_matches_job_id_jobs", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["resume_version_id"],
            ["resumes.id"],
            name="fk_job_matches_resume_version_id_resumes",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("candidate_id", "job_id", name="uq_job_matches_candidate_job"),
        sa.CheckConstraint(
            "eligibility IN ('eligible', 'not_eligible', 'needs_review')",
            name=op.f("ck_job_matches_eligibility_allowed"),
        ),
        sa.CheckConstraint(
            "match_score IS NULL OR (match_score >= 0 AND match_score <= 100)",
            name=op.f("ck_job_matches_match_score_range"),
        ),
    )
    op.create_index("ix_job_matches_candidate_score", "job_matches", ["candidate_id", "match_score"])
    op.create_index("ix_job_matches_job_id", "job_matches", ["job_id"])

    # ------------------------------------------------------------ applications
    op.create_table(
        "applications",
        _id_column(),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("job_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("resume_version_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=24), server_default=sa.text("'prepared'"), nullable=False),
        sa.Column("generated_content", JSONB, nullable=True),
        sa.Column("content_hash", sa.CHAR(length=64), nullable=True),
        sa.Column("validation_result", JSONB, nullable=True),
        sa.Column("submitted_at", UTC, nullable=True),
        _created_at(),
        _updated_at(),
        sa.Column("deleted_at", UTC, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_applications"),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["users.id"],
            name="fk_applications_candidate_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name="fk_applications_job_id_jobs", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["resume_version_id"],
            ["resumes.id"],
            name="fk_applications_resume_version_id_resumes",
            ondelete="RESTRICT",
        ),
        # Duplicate-application protection.
        sa.UniqueConstraint("candidate_id", "job_id", name="uq_applications_candidate_job"),
        sa.CheckConstraint(
            "status IN ('prepared', 'awaiting_approval', 'approved', "
            "'submission_pending', 'submitted', 'failed', 'unknown', 'rejected')",
            name=op.f("ck_applications_status_allowed"),
        ),
    )
    op.create_index("ix_applications_candidate_status", "applications", ["candidate_id", "status"])
    op.create_index("ix_applications_status", "applications", ["status"])
    op.create_index("ix_applications_job_id", "applications", ["job_id"])

    op.create_table(
        "application_documents",
        _id_column(),
        sa.Column("application_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_type", sa.String(length=24), nullable=False),
        sa.Column("version_number", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=False),
        sa.Column("file_type", sa.String(length=16), nullable=False),
        sa.Column("file_hash", sa.CHAR(length=64), nullable=True),
        sa.Column("content_hash", sa.CHAR(length=64), nullable=True),
        sa.Column("generated_by", sa.String(length=16), server_default=sa.text("'llm'"), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name="pk_application_documents"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name="fk_application_documents_application_id_applications",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("storage_key", name="uq_application_documents_storage_key"),
        sa.UniqueConstraint(
            "application_id",
            "document_type",
            "version_number",
            name="uq_application_documents",
        ),
        sa.CheckConstraint(
            "document_type IN ('resume', 'cover_letter', 'summary', 'other')",
            name=op.f("ck_application_documents_document_type_allowed"),
        ),
        sa.CheckConstraint(
            "version_number >= 1", name=op.f("ck_application_documents_version_number_positive")
        ),
        sa.CheckConstraint(
            "file_type IN ('pdf', 'docx', 'txt', 'json')",
            name=op.f("ck_application_documents_file_type_allowed"),
        ),
        sa.CheckConstraint(
            "generated_by IN ('llm', 'candidate', 'template')",
            name=op.f("ck_application_documents_generated_by_allowed"),
        ),
    )

    op.create_table(
        "application_answers",
        _id_column(),
        sa.Column("application_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("order_index", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("source_fact_ids", JSONB, server_default=sa.text("'[]'"), nullable=False),
        sa.Column("needs_review", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        _created_at(),
        _updated_at(),
        sa.PrimaryKeyConstraint("id", name="pk_application_answers"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name="fk_application_answers_application_id_applications",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("application_id", "order_index", name="uq_application_answers"),
        sa.CheckConstraint(
            "order_index >= 0", name=op.f("ck_application_answers_order_index_non_negative")
        ),
    )

    # --------------------------------------------------------------- approvals
    op.create_table(
        "approval_records",
        _id_column(),
        sa.Column("application_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("approved_content_hash", sa.CHAR(length=64), nullable=False),
        sa.Column(
            "approval_status",
            sa.String(length=16),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column("approved_at", UTC, server_default=NOW, nullable=False),
        sa.Column("revoked_at", UTC, nullable=True),
        sa.Column("revoked_reason", sa.String(length=255), nullable=True),
        sa.Column("request_ip", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name="pk_approval_records"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name="fk_approval_records_application_id_applications",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["users.id"],
            name="fk_approval_records_candidate_id_users",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "approval_status IN ('active', 'revoked', 'superseded')",
            name=op.f("ck_approval_records_approval_status_allowed"),
        ),
        sa.CheckConstraint(
            "length(approved_content_hash) = 64",
            name=op.f("ck_approval_records_approved_content_hash_length"),
        ),
    )
    op.create_index(
        "ix_approval_records_application_status", "approval_records", ["application_id", "approval_status"]
    )
    op.create_index("ix_approval_records_candidate_id", "approval_records", ["candidate_id"])
    op.create_index(
        "uq_approval_records_active_per_application",
        "approval_records",
        ["application_id"],
        unique=True,
        postgresql_where=sa.text("approval_status = 'active'"),
    )

    # -------------------------------------------------------------- automation
    op.create_table(
        "automation_runs",
        _id_column(),
        sa.Column("application_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("adapter", sa.String(length=64), nullable=False),
        sa.Column(
            "attempt_status", sa.String(length=24), server_default=sa.text("'queued'"), nullable=False
        ),
        sa.Column("started_at", UTC, nullable=True),
        sa.Column("completed_at", UTC, nullable=True),
        sa.Column("verification_evidence", JSONB, nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        _created_at(),
        _updated_at(),
        sa.PrimaryKeyConstraint("id", name="pk_automation_runs"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name="fk_automation_runs_application_id_applications",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("idempotency_key", name="uq_automation_runs_idempotency_key"),
        sa.CheckConstraint(
            "attempt_status IN ('queued', 'running', 'awaiting_confirmation', "
            "'submitted', 'failed', 'unknown', 'cancelled')",
            name=op.f("ck_automation_runs_attempt_status_allowed"),
        ),
    )
    op.create_index("ix_automation_runs_application_id", "automation_runs", ["application_id"])
    op.create_index(
        "uq_automation_runs_one_active",
        "automation_runs",
        ["application_id"],
        unique=True,
        postgresql_where=sa.text(
            "attempt_status IN ('queued', 'running', 'awaiting_confirmation')"
        ),
    )

    # ---------------------------------------------------------------- workflow
    op.create_table(
        "workflow_runs",
        _id_column(),
        sa.Column("application_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("graph_thread_id", sa.String(length=128), nullable=False),
        sa.Column(
            "workflow_status", sa.String(length=24), server_default=sa.text("'pending'"), nullable=False
        ),
        sa.Column("current_node", sa.String(length=64), nullable=True),
        sa.Column("checkpoint_reference", sa.String(length=255), nullable=True),
        sa.Column("node_history", JSONB, nullable=True),
        _created_at(),
        _updated_at(),
        sa.PrimaryKeyConstraint("id", name="pk_workflow_runs"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name="fk_workflow_runs_application_id_applications",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["users.id"],
            name="fk_workflow_runs_candidate_id_users",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("graph_thread_id", name="uq_workflow_runs_graph_thread_id"),
        sa.CheckConstraint(
            "workflow_status IN ('pending', 'running', 'awaiting_approval', "
            "'awaiting_submission', 'completed', 'failed', 'cancelled')",
            name=op.f("ck_workflow_runs_workflow_status_allowed"),
        ),
    )
    op.create_index(
        "ix_workflow_runs_candidate_status", "workflow_runs", ["candidate_id", "workflow_status"]
    )
    op.create_index("ix_workflow_runs_application_id", "workflow_runs", ["application_id"])

    # ------------------------------------------------------------------- audit
    op.create_table(
        "audit_logs",
        _id_column(),
        sa.Column("actor_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("actor_role", sa.String(length=16), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=True),
        sa.Column("entity_type", sa.String(length=48), nullable=True),
        sa.Column("entity_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("correlation_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("outcome", sa.String(length=16), server_default=sa.text("'success'"), nullable=False),
        sa.Column("details", JSONB, nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name="pk_audit_logs"),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_audit_logs_actor_user_id_users",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "outcome IN ('success', 'failure', 'denied')", name=op.f("ck_audit_logs_outcome_allowed")
        ),
        sa.CheckConstraint(
            "actor_role IS NULL OR actor_role IN ('candidate', 'admin', 'worker', 'system')",
            name=op.f("ck_audit_logs_actor_role_allowed"),
        ),
    )
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])
    op.create_index("ix_audit_logs_actor_created", "audit_logs", ["actor_user_id", "created_at"])
    op.create_index("ix_audit_logs_entity", "audit_logs", ["entity_type", "entity_id"])
    op.create_index("ix_audit_logs_action_created", "audit_logs", ["action", "created_at"])


def downgrade() -> None:
    # Reverse dependency order. Indexes drop with their table.
    op.drop_table("audit_logs")
    op.drop_table("workflow_runs")
    op.drop_table("automation_runs")
    op.drop_table("approval_records")
    op.drop_table("application_answers")
    op.drop_table("application_documents")
    op.drop_table("applications")
    op.drop_table("job_matches")
    op.drop_table("job_skills")
    op.drop_table("jobs")
    op.drop_table("candidate_skills")
    op.drop_table("skills")
    op.drop_table("resumes")
    op.drop_table("user_preferences")
    op.drop_table("candidate_profiles")
    op.drop_table("users")
