"""Readiness: `GET /ready` says whether this replica can serve (core US-26).

Managed by ai-factory-core (stack package `fastapi`): do not edit; a change comes from core with
product sync. `/health` is liveness and has no dependencies; `/ready` checks the database with a
short timeout and that its migrations are not behind the code. Both stay outside the exported
schema and `/v1`, without authentication.

The answer is 200 `{"status": "ok"}`, or a 503 problem document (no details, as every 5xx) logged
as `readiness_failed` with its `reason`. A database at a revision the code does not know is ready:
a newer release migrated it, and old replicas keep serving during a rolling deployment with
expand/contract (ADR-0039). The identity provider is never checked: it is shared by every replica,
so its outage would make all of them unready at once; its health belongs to monitoring.
"""

from __future__ import annotations

import logging
from collections.abc import Collection
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from app.core import problems
from app.core.db import database_url, sqlstate
from app.core.settings import get_settings

# Seconds to connect, to wait for the pool and for each answer of the database.
TIMEOUT = 2.0
UNDEFINED_TABLE = "42P01"
API = Path(__file__).resolve().parents[2]

MigrationState = Literal["current", "ahead", "behind", "none"]
logger = logging.getLogger(__name__)
router = APIRouter()


def migration_state(
    database: Collection[str], known: Collection[str], heads: Collection[str]
) -> MigrationState:
    """Where the database's revisions stand against the code's.

    `database` holds the revisions of `alembic_version` (empty without the table), `known` every
    revision of the code and `heads` its heads. `"none"`: the code has no revision; `"ahead"`: the
    database has one the code does not know; `"behind"`: it has a known one that is not a head, or
    none at all; `"current"`: every one is a head.
    """
    if not known:
        return "none"
    if any(revision not in known for revision in database):
        return "ahead"
    if not database or any(revision not in heads for revision in database):
        return "behind"
    return "current"


class Probe:
    """The readiness check of one database; its pool holds a single connection."""

    def __init__(self, url: URL, alembic_ini: Path = API / "alembic.ini") -> None:
        scripts = ScriptDirectory.from_config(Config(str(alembic_ini)))
        self.known = frozenset(script.revision for script in scripts.walk_revisions())
        self.heads = frozenset(scripts.get_heads())
        self.engine = create_engine(
            url,
            connect_args={"timeout": TIMEOUT},  # the driver's socket timeout
            pool_size=1,
            max_overflow=0,
            pool_timeout=TIMEOUT,
            pool_pre_ping=True,
        )

    def database_revisions(self) -> list[str]:
        """`SELECT 1`, then the revisions of `alembic_version` (empty without the table)."""
        with self.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            try:
                return list(connection.execute(text("SELECT version_num FROM alembic_version")).scalars())
            except DBAPIError as exc:
                if sqlstate(exc) == UNDEFINED_TABLE:
                    return []
                raise

    def check(self) -> dict[str, object] | None:
        """None when ready; otherwise the log fields of the failure, `reason` first."""
        try:
            database = self.database_revisions()
        # Refused, timed out, the pool exhausted or an error of the database; pg8000 lets a timeout
        # of its SSL request through as a bare OSError (TimeoutError).
        except (SQLAlchemyError, OSError) as exc:
            cause = exc.orig if isinstance(exc, DBAPIError) and exc.orig is not None else exc
            return {"reason": "database_unavailable", "cause": f"{type(cause).__name__}: {cause}"}
        if migration_state(database, self.known, self.heads) == "behind":
            return {"reason": "migrations_behind", "database": sorted(database), "heads": sorted(self.heads)}
        return None


@lru_cache
def get_probe() -> Probe:
    """FastAPI dependency: the probe of the application's database (tests override it)."""
    return Probe(database_url(get_settings()))


@router.get("/ready", include_in_schema=False, response_model=None)
def ready(probe: Annotated[Probe, Depends(get_probe)]) -> dict[str, str] | JSONResponse:
    failure = probe.check()
    if failure is not None:
        logger.warning("readiness_failed", extra=failure)
        return problems.problem(503)
    return {"status": "ok"}
