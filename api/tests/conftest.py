"""Shared fixtures. Tests marked `db` run on the PostgreSQL of `compose.yaml` (ADR-0055) and its
Azure Blob Storage emulator (T-03, core T-74).

A missing database or emulator fails the run (never a skip): start them with
`docker compose -f api/compose.yaml up -d --wait db idp azurite` and set
`BLOB_CONNECTION_STRING=UseDevelopmentStorage=true`. Report files go to a throwaway container of the
session (`BLOB_CONTAINER` set for the session), which every store of the process
(`app.core.blob.blob_store`) uses; it is deleted at the end.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import settings
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError

from app.core.blob import BlobStore, BlobStoreError, blob_store
from app.core.db import database_url
from app.core.settings import get_settings

API = Path(__file__).resolve().parents[1]
# Gate 3 reads the canon at import; without it there is nothing to collect (scripts/gates.py).
collect_ignore_glob = [] if (API.parent / "contracts" / "openapi.yaml").is_file() else ["contract/*"]
HINT = "PostgreSQL is not reachable: run `docker compose -f api/compose.yaml up -d --wait db` (ADR-0055)"
BLOB_HINT = (
    "The Blob Storage emulator is not reachable: run `docker compose -f api/compose.yaml up -d --wait "
    "azurite` and set BLOB_CONNECTION_STRING=UseDevelopmentStorage=true (T-03, core T-74)"
)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--contract-examples", default="25", help="Hypothesis examples per operation (gate 3)")


def pytest_configure(config: pytest.Config) -> None:
    examples = int(config.getoption("--contract-examples"))
    settings.register_profile("contract", max_examples=examples, deadline=None)
    settings.load_profile("contract")


@pytest.fixture
def app() -> FastAPI:
    """The application with a request limit no test reaches: the counts live in the database the
    whole session shares, so the calls of quick tests of one subject would otherwise add up within a
    second across tests. tests/test_rate_limit.py makes its own applications with the real limit."""
    from app.main import create_app

    application = create_app()
    application.state.rate_limit_per_second = 1_000_000
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def _admin_engine() -> Engine:
    return create_engine(database_url(get_settings(), "postgres"), isolation_level="AUTOCOMMIT")


@pytest.fixture(scope="session")
def database() -> Iterator[str]:
    """A throwaway database migrated to head; its name is returned."""
    admin = _admin_engine()
    name = f"test_{secrets.token_hex(4)}"
    try:
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
    except DBAPIError as exc:  # pg8000: InterfaceError when refused, OperationalError otherwise
        pytest.fail(f"{HINT}: {exc.orig}")
    try:
        config = Config(str(API / "alembic.ini"))
        config.attributes["url"] = database_url(get_settings(), name)
        command.upgrade(config, "head")
        yield name
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def db_engine(database: str) -> Iterator[Engine]:
    engine = create_engine(database_url(get_settings(), database))
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def blob_container() -> Iterator[BlobStore]:
    """The session's throwaway container of report files on the emulator, deleted at the end."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("BLOB_CONTAINER", f"test-{secrets.token_hex(4)}")
        get_settings.cache_clear()
        blob_store.cache_clear()
        store = blob_store()
        try:
            store.create_container()
        except BlobStoreError as exc:  # no connection string, or the emulator is not running
            pytest.fail(f"{BLOB_HINT}: {exc}")
        yield store
        store.delete_container()
    get_settings.cache_clear()
    blob_store.cache_clear()


@pytest.fixture(autouse=True)
def _report_files(request: pytest.FixtureRequest) -> None:
    """Every test marked `db` stores report files in the session's container."""
    if request.node.get_closest_marker("db") is not None:
        request.getfixturevalue("blob_container")


@pytest.fixture
def store(blob_container: BlobStore) -> BlobStore:
    """The store of report files the application and the worker use in this test."""
    return blob_container
