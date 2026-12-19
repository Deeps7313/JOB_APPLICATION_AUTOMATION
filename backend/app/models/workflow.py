"""``workflow_runs``: durable pointer to a LangGraph thread.

The graph's own checkpoints live in the checkpointer store. This table is what
the API lists and authorizes against, which is why ``candidate_id`` is NOT NULL
even though ``application_id`` may be NULL while a workflow is still at job
level: ``GET /api/workflows/{id}`` has to be able to prove ownership without
resolving a chain of optional foreign keys.

``node_history`` records node names and outcomes only. No generated content and
no secrets are duplicated here.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, JSONType, TimestampMixin, UuidPrimaryKeyMixin

WORKFLOW_STATUSES: tuple[str, ...] = (
    "pending",
    "running",
    "awaiting_approval",
    "awaiting_submission",
    "completed",
    "failed",
    "cancelled",
)


class WorkflowRun(UuidPrimaryKeyMixin, TimestampMixin, Base):
    """One application preparation workflow, resumable across restarts."""

    __tablename__ = "workflow_runs"
    __table_args__ = (
        CheckConstraint(
            "workflow_status IN ('pending', 'running', 'awaiting_approval', "
            "'awaiting_submission', 'completed', 'failed', 'cancelled')",
            name="workflow_status_allowed",
        ),
        Index("ix_workflow_runs_candidate_status", "candidate_id", "workflow_status"),
        Index("ix_workflow_runs_application_id", "application_id"),
    )

    # NULL while the workflow has not yet created an application row.
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("applications.id", ondelete="SET NULL"), nullable=True
    )
    # Ownership anchor for every authorization check on this workflow.
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # LangGraph thread id. UNIQUE so a resumed workflow cannot fork its thread.
    graph_thread_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    workflow_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    # Last node that ran, for support and recovery.
    current_node: Mapped[str | None] = mapped_column(String(64), nullable=True)
    checkpoint_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Ordered {node, at, outcome} trail. No content, no secrets.
    node_history: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONType, nullable=True)
