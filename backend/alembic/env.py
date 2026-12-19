"""Alembic environment for the JobApply AI schema.

Two deliberate choices:

- The connection URL comes from ``app.core.config.get_settings()``, the same
  validated settings object the application uses. Alembic therefore cannot drift
  onto a different database, and no credential is ever written to a committed
  ini file.
- Online migrations run through the async engine, because the only PostgreSQL
  driver in this project is ``asyncpg``. Offline mode (``alembic upgrade head
  --sql``) needs no driver connection at all, which is how the baseline is
  verified in environments without a database server.
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

import app.models  # noqa: F401  registers every table on Base.metadata
from alembic import context
from app.core.config import get_settings
from app.database.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _database_url() -> str:
    """Resolve the DSN from validated application settings.

    An explicit ``sqlalchemy.url`` on the Alembic config takes precedence, which
    lets an operator point a one-off migration at a specific database without
    editing the environment.
    """
    override = config.get_main_option("sqlalchemy.url", None)
    if override:
        return override
    return get_settings().database_url


def run_migrations_offline() -> None:
    """Emit SQL without connecting, for review and for environments with no server."""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_async_engine(_database_url(), poolclass=pool.NullPool)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
