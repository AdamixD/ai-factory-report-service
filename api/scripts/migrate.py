"""The migration step of a deployment: `alembic upgrade head` under a PostgreSQL advisory lock.

Managed by ai-factory-core (stack package `fastapi`, core US-26): do not edit; a change comes from
core with product sync. The application never migrates at start; the same image runs this step with
another command before the new release takes traffic (compose service `migrate`).

A second run at the same time waits for the lock, then finds nothing to do. Each step logs one JSON
entry (`migration_lock_wait`, `migration_finished` with `from` and `to`, or `migration_failed` with
the exception); a failure exits 1. The database comes from `Settings` (`DB_*`).

Usage: uv run python -m scripts.migrate   (exit 0 = the database is at head)
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, Connection, create_engine, text

from app.core.db import database_url
from app.core.logging import configure_logging
from app.core.settings import get_settings

# The advisory lock key of the migration step: a fixed 64-bit number ("afmigrat").
LOCK = 0x6166_6D69_6772_6174
API = Path(__file__).resolve().parents[1]
logger = logging.getLogger(__name__)


def revisions(connection: Connection) -> list[str]:
    """The database's Alembic revisions; empty without a version table."""
    if connection.execute(text("SELECT to_regclass('alembic_version')")).scalar() is None:
        return []
    return sorted(connection.execute(text("SELECT version_num FROM alembic_version")).scalars())


def run(url: URL, alembic_ini: Path = API / "alembic.ini") -> int:
    """Upgrade the database at `url` to head under the lock; 0 on success, 1 on failure."""
    # Autocommit: the lock is held by the session, and no transaction of this connection stays open
    # while the migrations run on their own connection (migrations/env.py).
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            logger.info("migration_lock_wait", extra={"lock": LOCK})
            connection.execute(text("SELECT pg_advisory_lock(:lock)"), {"lock": LOCK})
            try:
                before = revisions(connection)
                config = Config(str(alembic_ini))
                config.attributes["url"] = url
                command.upgrade(config, "head")
                after = revisions(connection)
            finally:
                connection.execute(text("SELECT pg_advisory_unlock(:lock)"), {"lock": LOCK})
        logger.info("migration_finished", extra={"from": before, "to": after})
        return 0
    except Exception:  # every failure of the step is logged and ends it with exit 1
        logger.exception("migration_failed")
        return 1
    finally:
        engine.dispose()


def main() -> int:
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)
    return run(database_url(settings))


if __name__ == "__main__":
    sys.exit(main())
