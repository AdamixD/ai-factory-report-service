"""Throwaway databases for the managed tests marked `db` (core US-26, #371 R3-1).

Managed by ai-factory-core (stack package `fastapi`): do not edit. The tests of the migration step
and of readiness each need an empty database of their own on the PostgreSQL of `compose.yaml`
(ADR-0055); this is the one copy of how it is made, named and dropped. A missing database fails the
test with `HINT`, never a skip.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import DBAPIError

from app.core.db import database_url
from app.core.settings import get_settings

HINT = "PostgreSQL is not reachable: run `docker compose -f api/compose.yaml up -d --wait db` (ADR-0055)"


@contextmanager
def throwaway_database() -> Iterator[URL]:
    """Create a database without any table, yield its URL, and drop it afterwards."""
    admin = create_engine(database_url(get_settings(), "postgres"), isolation_level="AUTOCOMMIT")
    name = f"test_{secrets.token_hex(4)}"
    try:
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
    except DBAPIError as exc:
        admin.dispose()
        pytest.fail(f"{HINT}: {exc.orig}")
    try:
        yield database_url(get_settings(), name)
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
