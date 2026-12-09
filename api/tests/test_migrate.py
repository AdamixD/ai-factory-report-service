"""The migration step under its advisory lock (core US-26), on the PostgreSQL of `compose.yaml`.

Managed by ai-factory-core (stack package `fastapi`): do not edit. Each test migrates a fresh,
empty database of its own, so it holds whatever revisions the product has.
"""

from __future__ import annotations

import logging
import secrets
import shutil
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import URL, create_engine, inspect, text

from app.core.db import database_url
from app.core.settings import get_settings
from scripts import migrate
from tests.databases import throwaway_database

API = Path(__file__).resolve().parents[1]


@pytest.fixture
def empty_database() -> Iterator[URL]:
    """A throwaway database without any table; its URL is returned."""
    with throwaway_database() as url:
        yield url


def code_heads() -> list[str]:
    return sorted(ScriptDirectory.from_config(Config(str(API / "alembic.ini"))).get_heads())


def has_version_table(url: URL) -> bool:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return inspect(connection).has_table("alembic_version")
    finally:
        engine.dispose()


def at_head(url: URL) -> bool:
    """The version table exists (even a product without revisions gets it) and holds the heads."""
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            if not inspect(connection).has_table("alembic_version"):
                return False
            return sorted(MigrationContext.configure(connection).get_current_heads()) == code_heads()
    finally:
        engine.dispose()


@pytest.mark.db
def test_two_runs_at_the_same_time_both_succeed_and_leave_the_database_at_head(
    empty_database: URL, caplog: pytest.LogCaptureFixture
) -> None:
    results: list[int] = []
    runs = [threading.Thread(target=lambda: results.append(migrate.run(empty_database))) for _ in range(2)]
    with caplog.at_level("INFO", logger=migrate.__name__):
        for thread in runs:
            thread.start()
        for thread in runs:
            thread.join(timeout=60)
    assert results == [0, 0]
    assert at_head(empty_database)
    events = [record.getMessage() for record in caplog.records if record.name == migrate.__name__]
    assert events.count("migration_lock_wait") == 2
    assert events.count("migration_finished") == 2


@pytest.mark.db
def test_a_held_lock_delays_the_run_until_it_is_released(empty_database: URL) -> None:
    holder = create_engine(empty_database, isolation_level="AUTOCOMMIT")
    results: list[int] = []
    run = threading.Thread(target=lambda: results.append(migrate.run(empty_database)))
    try:
        with holder.connect() as connection:
            connection.execute(text("SELECT pg_advisory_lock(:lock)"), {"lock": migrate.LOCK})
            run.start()
            run.join(timeout=1.5)
            assert run.is_alive(), "the run did not wait for the lock"
            assert not has_version_table(empty_database), "the run migrated while the lock was held"
            connection.execute(text("SELECT pg_advisory_unlock(:lock)"), {"lock": migrate.LOCK})
        run.join(timeout=60)
    finally:
        holder.dispose()
    assert results == [0]
    assert at_head(empty_database)


@pytest.mark.db
def test_the_run_logs_the_revisions_before_and_after(
    empty_database: URL, caplog: pytest.LogCaptureFixture
) -> None:
    heads = code_heads()
    with caplog.at_level("INFO", logger=migrate.__name__):
        assert migrate.run(empty_database) == 0
        assert migrate.run(empty_database) == 0
    finished = [record for record in caplog.records if record.getMessage() == "migration_finished"]
    assert [(r.__dict__["from"], r.__dict__["to"]) for r in finished] == [([], heads), (heads, heads)]


def failed(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.getMessage() == "migration_failed"]


@pytest.mark.db
def test_a_database_it_cannot_reach_is_logged_and_exits_1(caplog: pytest.LogCaptureFixture) -> None:
    missing = database_url(get_settings(), f"missing_{secrets.token_hex(4)}")
    with caplog.at_level("INFO", logger=migrate.__name__):
        assert migrate.run(missing) == 1
    assert len(failed(caplog)) == 1
    assert failed(caplog)[0].exc_info is not None


@pytest.mark.db
def test_a_failing_migration_is_logged_exits_1_and_releases_the_lock(
    empty_database: URL, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The product's environment with one migration that fails in the database."""
    shutil.copy(API / "alembic.ini", tmp_path / "alembic.ini")
    (tmp_path / "migrations" / "versions").mkdir(parents=True)
    shutil.copy(API / "migrations" / "env.py", tmp_path / "migrations" / "env.py")
    (tmp_path / "migrations" / "versions" / "0001_fails.py").write_text(FAILING, encoding="utf-8")
    with caplog.at_level("INFO", logger=migrate.__name__):
        assert migrate.run(empty_database, tmp_path / "alembic.ini") == 1
    assert len(failed(caplog)) == 1
    assert "division by zero" in str(failed(caplog)[0].exc_info)
    holder = create_engine(empty_database, isolation_level="AUTOCOMMIT")
    try:
        with holder.connect() as connection:
            lock = {"lock": migrate.LOCK}
            assert connection.execute(text("SELECT pg_try_advisory_lock(:lock)"), lock).scalar_one()
            connection.execute(text("SELECT pg_advisory_unlock(:lock)"), lock)
    finally:
        holder.dispose()


FAILING = """\
from alembic import op

revision = "f0f0f0f0f0f0"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SELECT 1 / 0")


def downgrade() -> None:
    pass
"""
