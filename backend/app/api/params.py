"""Validated parameter types shared by the whole API surface.

Identifiers are opaque, server-generated tokens. Constraining them at the edge
means a malformed id is rejected during request validation and never reaches a
service, an ORM query or a filesystem lookup. That removes path traversal and
SQL-fragment payloads as a class rather than relying on each handler to sanitise.

The pattern is anchored and length-bounded: 1-64 characters, alphanumeric with
interior underscores or hyphens. It deliberately excludes ``/``, ``.``, quotes,
whitespace, ``%`` and control characters.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Header, Path

_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"

# Idempotency keys are client-generated, so allow a slightly wider charset while
# keeping them bounded and free of path or quote characters.
_IDEMPOTENCY_KEY_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}$"

OpaqueId = Annotated[
    str,
    Path(
        min_length=1,
        max_length=64,
        pattern=_ID_PATTERN,
        description="Opaque server-generated resource identifier.",
    ),
]

IdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        pattern=_IDEMPOTENCY_KEY_PATTERN,
        description=(
            "Client-generated key that makes a submission attempt idempotent. "
            "Required before an irreversible action can be authorised."
        ),
    ),
]
