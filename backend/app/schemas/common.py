"""Shared Pydantic v2 contracts: the error envelope and health payload.

Every other schema is owned by the phase that introduces it
(`docs/api_contract.md` section 8). Nothing here carries a candidate, user or
owner identifier: identity always comes from the authenticated session.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ErrorDetail(BaseModel):
    """Machine-readable failure description."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(description="Stable machine code, see api_contract.md section 9")
    message: str = Field(description="Human-readable, non-sensitive description")
    request_id: str | None = Field(default=None, description="Correlation id for support")
    details: list[str] | None = Field(
        default=None,
        description="Short non-sensitive identifiers, e.g. failed submission-guard checks",
    )


class ErrorResponse(BaseModel):
    """Standard error envelope returned by every failing endpoint."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail


class HealthResponse(BaseModel):
    """Liveness payload. Deliberately free of versions, paths and dependency state."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    service: str = "jobapply-api"
