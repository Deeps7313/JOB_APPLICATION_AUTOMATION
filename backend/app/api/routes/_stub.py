"""Helper for endpoints whose contract is fixed now but whose handler lands later.

Phase 1 pins the API surface from `docs/api_contract.md` so the frontend can be
built against stable paths. Every such route answers 501 with the standard error
envelope, which is honest: the endpoint exists in the contract, it is not
implemented, and nothing is silently pretended.

The response carries only a phase tag. No roadmap detail, no schema, no stack.
"""

from __future__ import annotations

from typing import NoReturn

from app.core.exceptions import NotImplementedFeatureError


def not_implemented(phase: str) -> NoReturn:
    """Raise the standard 501 error for a route reserved for a later phase."""
    raise NotImplementedFeatureError(details=[f"phase:{phase}"])
