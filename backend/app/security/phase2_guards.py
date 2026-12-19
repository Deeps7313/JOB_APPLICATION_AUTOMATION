from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session


class SlidingWindowRateLimiter:
    """In-process rate limiter for MVP; swap for shared Redis store in multi-worker prod."""

    def __init__(self, max_requests: int = 10, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                return False
            bucket.append(now)
            return True


login_rate_limiter = SlidingWindowRateLimiter(max_requests=8, window_seconds=60)
register_rate_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=60)


def record_audit_event(
    db: Session,
    *,
    action: str,
    outcome: str,
    actor_user_id: UUID | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Append an audit log entry if the AuditLog ORM model is present in Phase 1."""
    try:
        from app.models.audit_log import AuditLog  # type: ignore[import-not-found]
    except ImportError:
        return

    entry = AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        outcome=outcome,
        resource_type=resource_type,
        resource_id=resource_id,
        details=metadata or {},
    )
    db.add(entry)
