"""Parity between the ORM models and the Alembic baseline migration.

A PostgreSQL server is not available in every environment this suite runs in, so
parity is proven without one: the baseline revision is rendered offline to
PostgreSQL DDL and every named constraint and index it emits is compared against
the SQLAlchemy metadata.

That catches the drift that actually happens in practice - a column, constraint
or index changed on the models without a matching migration - and it fails in
both directions, so a migration that adds something the models do not describe is
reported too.

What this test does *not* prove: that a live database applies the migration
cleanly. That is a deployment check (`alembic upgrade head` against a real
server), and it is listed as a Phase 1 limitation in the README.
"""

from __future__ import annotations

import io
import re
from functools import lru_cache
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

import app.models  # noqa: F401  registers every table on Base.metadata
from app.database.base import Base
from app.models import EXPECTED_TABLES

pytestmark = [pytest.mark.integration]

BACKEND_DIR = Path(__file__).resolve().parents[2]

#: Alembic writes its own bookkeeping table; it is not part of the domain schema.
ALEMBIC_VERSION_TABLE = "alembic_version"

#: A DSN used only to select the PostgreSQL dialect for offline rendering.
#: No connection is opened, and the value is not a real credential.
OFFLINE_DSN = "postgresql+asyncpg://offline:offline@localhost:5432/jobapply"

_CREATE_TABLE = re.compile(r"^CREATE TABLE (\w+)", re.MULTILINE)
_NAMED_CONSTRAINT = re.compile(r"CONSTRAINT (\w+)", re.MULTILINE)
_CREATE_INDEX = re.compile(r"^CREATE (?:UNIQUE )?INDEX (\w+)", re.MULTILINE)
_DROP_TABLE = re.compile(r"^DROP TABLE (\w+)", re.MULTILINE)


def _alembic_config(buffer: io.StringIO | None = None) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", OFFLINE_DSN)
    if buffer is not None:
        config.output_buffer = buffer
    return config


@lru_cache(maxsize=1)
def baseline_sql() -> str:
    """Render the baseline revision to PostgreSQL DDL without connecting."""
    buffer = io.StringIO()
    command.upgrade(_alembic_config(buffer), "head", sql=True)
    return buffer.getvalue()


def metadata_names() -> set[str]:
    """Every named constraint and index declared by the models."""
    names: set[str] = set()
    for table in Base.metadata.tables.values():
        names.update(
            constraint.name for constraint in table.constraints if constraint.name is not None
        )
        names.update(index.name for index in table.indexes if index.name is not None)
    return names


def migration_names(sql: str) -> set[str]:
    """Every named constraint and index emitted by the baseline migration."""
    names = set(_NAMED_CONSTRAINT.findall(sql)) | set(_CREATE_INDEX.findall(sql))
    # Alembic's own bookkeeping table is created by the migration runner, not by
    # the models, so its constraint is excluded from the comparison.
    return {name for name in names if not name.startswith(ALEMBIC_VERSION_TABLE)}


# ---------------------------------------------------------------------------
# Table set
# ---------------------------------------------------------------------------


def test_metadata_declares_exactly_the_documented_tables() -> None:
    declared = set(Base.metadata.tables)

    assert declared == set(EXPECTED_TABLES)
    assert len(declared) == 16


def test_baseline_creates_every_documented_table() -> None:
    created = set(_CREATE_TABLE.findall(baseline_sql()))

    assert created - {ALEMBIC_VERSION_TABLE} == set(EXPECTED_TABLES)


def test_baseline_creates_no_table_the_models_do_not_declare() -> None:
    created = set(_CREATE_TABLE.findall(baseline_sql()))

    assert created - {ALEMBIC_VERSION_TABLE, *EXPECTED_TABLES} == set()


# ---------------------------------------------------------------------------
# Constraint and index parity
# ---------------------------------------------------------------------------


def test_migration_and_metadata_agree_on_every_named_constraint_and_index() -> None:
    declared = metadata_names()
    emitted = migration_names(baseline_sql())

    assert declared - emitted == set(), "declared in models but missing from the migration"
    assert emitted - declared == set(), "emitted by the migration but not declared in models"


def test_migration_does_not_double_prefix_generated_names() -> None:
    """A naming-convention double prefix such as ck_ck_ would be a silent defect."""
    for name in migration_names(baseline_sql()):
        assert not name.startswith(("ck_ck_", "uq_uq_", "ix_ix_", "fk_fk_", "pk_pk_")), name


def test_partial_unique_indexes_carry_their_predicates() -> None:
    """The three 'at most one active row' indexes must keep their WHERE clause."""
    sql = baseline_sql()

    assert sql.count("CREATE UNIQUE INDEX") >= 3
    assert sql.count("WHERE") >= 3
    for index_name in (
        "uq_resumes_one_current",
        "uq_approval_records_active_per_application",
        "uq_automation_runs_one_active",
    ):
        assert index_name in sql


def test_duplicate_application_protection_is_present() -> None:
    """One application per candidate and job is a database constraint, not a check."""
    assert "uq_applications_candidate_job" in metadata_names()
    assert "uq_applications_candidate_job" in migration_names(baseline_sql())


# ---------------------------------------------------------------------------
# Reversibility
# ---------------------------------------------------------------------------


def test_baseline_downgrade_drops_every_table() -> None:
    buffer = io.StringIO()
    config = _alembic_config(buffer)
    command.upgrade(config, "head", sql=True)

    downgrade_buffer = io.StringIO()
    downgrade_config = _alembic_config(downgrade_buffer)
    command.downgrade(downgrade_config, "head:base", sql=True)

    dropped = set(_DROP_TABLE.findall(downgrade_buffer.getvalue()))

    assert set(EXPECTED_TABLES) <= dropped
