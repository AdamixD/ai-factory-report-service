"""The database engine and session (ADR-0055): PostgreSQL through SQLAlchemy only.

This is the only module that knows the driver (pg8000, BSD-3-Clause; plan decision 7 of
ai-factory-core spec 195). Switching the driver means changing `DRIVER` and the dependency.
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.settings import Settings, get_settings

DRIVER = "postgresql+pg8000"

# The audit columns' prefix and user table of docs/data-model.md (`data-model.audit-prefix` and
# `data-model.user-table` of .factory/factory.yaml, core ADR-0068). `app.core.audit` reads them;
# tests/test_audit.py fails when they differ from docs/generated/data-model/model.json.
AUDIT_PREFIX = "audit"
USER_TABLE = "consumer"


class Base(DeclarativeBase):
    """Base of every SQLAlchemy model; models live in `app/<domain>/models.py`."""


def database_url(settings: Settings, database: str | None = None) -> URL:
    return URL.create(
        DRIVER,
        username=settings.db_user,
        password=settings.db_password.get_secret_value() or None,
        host=settings.db_host,
        port=settings.db_port,
        database=database or settings.db_name,
    )


def sqlstate(exc: DBAPIError) -> str | None:
    """The PostgreSQL SQLSTATE of a driver error (pg8000 carries it in the `C` field of `args[0]`)."""
    details = exc.orig.args[0] if exc.orig is not None and exc.orig.args else None
    return str(details.get("C")) if isinstance(details, dict) and details.get("C") else None


@lru_cache
def get_engine() -> Engine:
    return create_engine(database_url(get_settings()), pool_pre_ping=True, hide_parameters=True)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, committed by the service."""
    factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    with factory() as session:
        yield session
