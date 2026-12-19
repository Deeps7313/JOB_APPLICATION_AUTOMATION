"""SQLAlchemy 2 models.

Importing this package registers every table on ``Base.metadata``. Alembic and
the metadata parity test both rely on that, so nothing else in the application
imports individual model modules directly from here without the package having
been imported first.

Table order follows the dependency order of the foreign keys: identity, resume,
skills, jobs, applications, approvals, automation, workflow, audit.
"""

from __future__ import annotations

from app.models.application import (
    Application,
    ApplicationAnswer,
    ApplicationDocument,
)
from app.models.approval import ApprovalRecord
from app.models.audit import AuditLog
from app.models.automation import AutomationRun
from app.models.job import Job, JobMatch, JobSkill
from app.models.resume import Resume
from app.models.skill import CandidateSkill, Skill
from app.models.user import CandidateProfile, User, UserPreferences
from app.models.workflow import WorkflowRun

__all__ = [
    "Application",
    "ApplicationAnswer",
    "ApplicationDocument",
    "ApprovalRecord",
    "AuditLog",
    "AutomationRun",
    "CandidateProfile",
    "CandidateSkill",
    "Job",
    "JobMatch",
    "JobSkill",
    "Resume",
    "Skill",
    "User",
    "UserPreferences",
    "WorkflowRun",
]

#: The 16 tables defined by docs/database_design.md, in dependency order.
EXPECTED_TABLES: tuple[str, ...] = (
    "users",
    "candidate_profiles",
    "user_preferences",
    "resumes",
    "skills",
    "candidate_skills",
    "jobs",
    "job_skills",
    "job_matches",
    "applications",
    "application_documents",
    "application_answers",
    "approval_records",
    "automation_runs",
    "workflow_runs",
    "audit_logs",
)
