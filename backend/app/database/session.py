"""Async engine, session factory and the FastAPI session dependency.

The engine is created lazily. Importing the application never requires a
reachable database, because the liveness probes must answer even when
PostgreSQL is down; a missing or malformed DSN therefore surfaces on first use
rather than at import time.

One session is yielded per request and always closed. An unhandled exception
rolls the transaction back before the error handler converts it into the
sanitized envelope, so a partially written approval or duplicate-application
attempt cannot be committed by accident.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings, get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def build_engine(settings: Settings) -> AsyncEngine:
    """Create an engine from validated settings.

    ``pool_pre_ping`` is on so a connection dropped by a database restart is
    replaced instead of surfacing as a mid-request failure.
    """
    return create_async_engine(
        settings.database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
    )


def get_engine() -> AsyncEngine:
    """Return the process-wide engine, creating it on first call."""
    global _engine
    if _engine is None:
        _engine = build_engine(get_settings())
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the process-wide session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """Yield one session for the lifetime of a request.

    Routes call ``commit()`` explicitly. Auto-commit is deliberately not
    enabled: an endpoint that forgets to commit fails loudly instead of
    silently persisting a half-finished approval transaction.
    """
    session = get_session_factory()()
    try:
        yield session
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def dispose_engine() -> None:
    """Dispose the engine pool and drop cached state (application shutdown)."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None


def reset_engine_state() -> None:
    """Forget cached engine state without awaiting disposal.

    Used by tests that swap the DSN between cases. The previous engine is left
    to be garbage collected; call ``dispose_engine`` when its pool matters.
    """
    global _engine, _session_factory
    _engine = None
    _session_factory = None
