"""Readiness `GET /ready` (core US-26): the database and its migrations, never the identity provider.

Managed by ai-factory-core (stack package `fastapi`): do not edit. The tests marked `db` run on the
PostgreSQL of `compose.yaml` and hold whatever revisions the product has: an empty database is
behind when the code has a revision and ready when it has none.
"""

from __future__ import annotations

import gc
import socket
import time
from collections.abc import Callable, Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import URL, create_engine, text

from app.core import readiness
from app.core.db import database_url
from app.core.problems import MEDIA_TYPE
from app.core.settings import get_settings
from scripts.http_probe import free_port
from tests.databases import throwaway_database

UNKNOWN = "f0f0f0f0f0f0"  # a revision of a newer release the code does not know


@pytest.mark.parametrize(
    ("database", "known", "heads", "state"),
    [
        ((), (), (), "none"),
        (("a1",), (), (), "none"),
        (("b2",), ("a1", "b2"), ("b2",), "current"),
        (("b2", "c3"), ("a1", "b2", "c3"), ("b2", "c3"), "current"),
        ((UNKNOWN,), ("a1", "b2"), ("b2",), "ahead"),
        (("b2", UNKNOWN), ("a1", "b2"), ("b2",), "ahead"),
        (("a1",), ("a1", "b2"), ("b2",), "behind"),
        (("a1", "c3"), ("a1", "b2", "c3"), ("b2", "c3"), "behind"),
        ((), ("a1",), ("a1",), "behind"),
    ],
)
def test_migration_state(
    database: tuple[str, ...], known: tuple[str, ...], heads: tuple[str, ...], state: str
) -> None:
    assert readiness.migration_state(database, known, heads) == state


def test_ready_is_outside_the_schema(app: FastAPI) -> None:
    assert "/ready" not in app.openapi()["paths"]
    assert "/health" not in app.openapi()["paths"]


@pytest.fixture
def ready(app: FastAPI) -> Iterator[Callable[[URL], TestClient]]:
    """`ready(url)`: a client whose `/ready` checks the database at `url`."""
    probes: list[readiness.Probe] = []
    clients: list[TestClient] = []

    def client_for(url: URL) -> TestClient:
        probe = readiness.Probe(url)
        probes.append(probe)
        app.dependency_overrides[readiness.get_probe] = lambda: probe
        clients.append(TestClient(app, raise_server_exceptions=False))
        return clients[-1]

    yield client_for
    for probe in probes:
        probe.engine.dispose()
    for client in clients:
        client.close()


@pytest.fixture
def empty_database() -> Iterator[URL]:
    """A throwaway database without any table; its URL is returned."""
    with throwaway_database() as url:
        yield url


def set_revisions(url: URL, revisions: list[str]) -> None:
    """Create Alembic's version table holding `revisions`."""
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE alembic_version (version_num varchar(32) NOT NULL, "
                    "CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))"
                )
            )
            for revision in revisions:
                connection.execute(text("INSERT INTO alembic_version VALUES (:r)"), {"r": revision})
    finally:
        engine.dispose()


def assert_not_ready(response_status: int, content_type: str, body: dict[str, object]) -> None:
    assert response_status == 503
    assert content_type == MEDIA_TYPE
    assert set(body) == {"type", "title", "status", "trace_id"}
    assert body["status"] == 503


def failures(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        str(getattr(record, "reason", ""))
        for record in caplog.records
        if record.getMessage() == "readiness_failed"
    ]


@pytest.mark.db
def test_a_database_at_head_is_ready(ready: Callable[[URL], TestClient], database: str) -> None:
    response = ready(database_url(get_settings(), database)).get("/ready")
    assert response.status_code == 200, response.text
    assert response.json() == {"status": "ok"}


@pytest.mark.db
def test_an_empty_database_is_ready_only_when_the_code_has_no_revision(
    ready: Callable[[URL], TestClient], empty_database: URL, caplog: pytest.LogCaptureFixture
) -> None:
    client = ready(empty_database)
    probe = readiness.Probe(empty_database)
    probe.engine.dispose()
    response = client.get("/ready")
    if probe.known:
        assert_not_ready(response.status_code, response.headers["content-type"], response.json())
        assert failures(caplog) == ["migrations_behind"]
    else:
        assert response.status_code == 200, response.text


@pytest.mark.db
def test_a_version_table_behind_the_heads_is_not_ready(
    ready: Callable[[URL], TestClient], empty_database: URL, caplog: pytest.LogCaptureFixture
) -> None:
    """An older known revision, or an empty table when the code has a single revision."""
    client = ready(empty_database)
    probe = readiness.Probe(empty_database)
    probe.engine.dispose()
    set_revisions(empty_database, sorted(probe.known - probe.heads)[:1])
    response = client.get("/ready")
    if probe.known:
        assert_not_ready(response.status_code, response.headers["content-type"], response.json())
        assert failures(caplog) == ["migrations_behind"]
    else:
        assert response.status_code == 200, response.text


@pytest.mark.db
def test_a_revision_the_code_does_not_know_is_ready(
    ready: Callable[[URL], TestClient], empty_database: URL
) -> None:
    """A newer release migrated the database; old replicas keep serving (expand/contract)."""
    set_revisions(empty_database, [UNKNOWN])
    response = ready(empty_database).get("/ready")
    assert response.status_code == 200, response.text
    assert response.json() == {"status": "ok"}


def test_an_unreachable_database_is_not_ready_within_5_seconds(
    ready: Callable[[URL], TestClient], caplog: pytest.LogCaptureFixture
) -> None:
    client = ready(database_url(get_settings()).set(host="127.0.0.1", port=free_port()))
    started = time.monotonic()
    response = client.get("/ready")
    assert time.monotonic() - started < 5
    assert_not_ready(response.status_code, response.headers["content-type"], response.json())
    assert failures(caplog) == ["database_unavailable"]


# pg8000 leaves the socket of a timed-out SSL request to the garbage collector.
@pytest.mark.filterwarnings(
    "ignore:Exception ignored while finalizing socket:pytest.PytestUnraisableExceptionWarning"
)
def test_a_database_that_does_not_answer_is_not_ready_within_5_seconds(
    ready: Callable[[URL], TestClient], caplog: pytest.LogCaptureFixture
) -> None:
    """A server that accepts the connection and never answers: the driver's timeout ends the wait."""
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        client = ready(database_url(get_settings()).set(host="127.0.0.1", port=silent.getsockname()[1]))
        started = time.monotonic()
        response = client.get("/ready")
        assert time.monotonic() - started < 5
    assert_not_ready(response.status_code, response.headers["content-type"], response.json())
    assert failures(caplog) == ["database_unavailable"]
    gc.collect()  # the leaked socket is finalized inside this test, under its warning filter


@pytest.mark.db
def test_ready_never_calls_the_identity_provider(database: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The issuer is a socket nobody answers: `/ready` stays 200 and never connects to it (FR-008)."""
    from app.core import auth
    from app.main import create_app

    with socket.socket() as issuer:
        issuer.bind(("127.0.0.1", 0))
        issuer.listen()
        issuer.setblocking(False)
        monkeypatch.setenv("OIDC_PROFILE", "local-entra")
        monkeypatch.setenv("OIDC_ISSUER", f"http://127.0.0.1:{issuer.getsockname()[1]}/local-entra")
        auth.get_validator.cache_clear()
        try:
            app = create_app()
            probe = readiness.Probe(database_url(get_settings(), database))
            app.dependency_overrides[readiness.get_probe] = lambda: probe
            with TestClient(app, raise_server_exceptions=False) as client:
                response = client.get("/ready")
            probe.engine.dispose()
        finally:
            auth.get_validator.cache_clear()
        assert response.status_code == 200, response.text
        with pytest.raises(BlockingIOError):
            issuer.accept()  # no connection reached the identity provider
