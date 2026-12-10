"""The render worker command `python -m scripts.render_worker` (US-06: FR-011, FR-012; ADR-0002)."""

from __future__ import annotations

import logging
import signal
import threading
import uuid
from collections.abc import Iterator
from datetime import datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import database_url
from app.core.settings import get_settings
from app.generation import service as generation
from app.reports.creation import Rendered
from app.reports.models import Report
from scripts import render_worker
from tests.oidc_issuer import Issuer
from tests.recipe_card_data import card
from tests.report_requests import WRITER, client, drop_queue, token

pytestmark = pytest.mark.db


@pytest.fixture
def sessions(db_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=db_engine, expire_on_commit=False)


@pytest.fixture
def api(app: FastAPI, sessions: sessionmaker[Session]) -> Iterator[tuple[TestClient, Issuer]]:
    drop_queue(sessions)
    issuer = Issuer()
    with client(app, sessions, issuer) as test_client:
        yield test_client, issuer


def status(sessions: sessionmaker[Session], uid: str) -> str:
    with sessions() as session:
        return session.scalars(
            select(Report.report_status_code).where(Report.report_uid == uuid.UUID(uid))
        ).one()


def test_once_renders_one_report_and_exits_0(
    api: tuple[TestClient, Issuer], sessions: sessionmaker[Session], database: str
) -> None:
    test_client, issuer = api
    answer = test_client.post("/v1/recipe-cards", json=card(), headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 202
    assert render_worker.run(database_url(get_settings(), database), once=True) == 0
    assert status(sessions, answer.json()["id"]) == "available"


def test_a_stop_during_a_rendering_finishes_that_report_and_takes_no_other(
    api: tuple[TestClient, Issuer],
    sessions: sessionmaker[Session],
    database: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_client, issuer = api
    headers = token(issuer, "formula-maker", WRITER)
    first = test_client.post("/v1/recipe-cards", json=card(), headers=headers).json()["id"]
    second = test_client.post("/v1/recipe-cards", json=card(), headers=headers).json()["id"]
    rendering, release = threading.Event(), threading.Event()
    render = generation.RENDERERS["recipe_card"]

    def slow(input_json: dict[str, Any], version: int, at: datetime) -> Rendered:
        rendering.set()
        release.wait(10)
        return render(input_json, version, at)

    monkeypatch.setitem(generation.RENDERERS, "recipe_card", slow)
    stop = threading.Event()
    worker = threading.Thread(
        target=render_worker.run,
        args=(database_url(get_settings(), database),),
        kwargs={"stop": stop, "idle": 0.05},
    )
    worker.start()
    assert rendering.wait(10)
    stop.set()  # as SIGTERM does, while the first report renders
    release.set()
    worker.join(timeout=10)
    assert not worker.is_alive()
    assert status(sessions, first) == "available"
    assert status(sessions, second) == "queued"


def test_main_stops_the_worker_on_sigterm_and_sigint(monkeypatch: pytest.MonkeyPatch) -> None:
    handlers: dict[int, Any] = {}
    stops: list[threading.Event] = []

    def run(_: object, *, once: bool, stop: threading.Event) -> int:
        stops.append(stop)
        return 0

    monkeypatch.setattr(signal, "signal", lambda number, handler: handlers.__setitem__(number, handler))
    monkeypatch.setattr(render_worker, "configure_logging", lambda *_: None)
    monkeypatch.setattr(render_worker, "run", run)
    assert render_worker.main([]) == 0
    assert set(handlers) == {signal.SIGTERM, signal.SIGINT}
    handlers[signal.SIGTERM](signal.SIGTERM, None)
    assert stops[0].is_set()


def test_a_stopped_worker_takes_no_report(
    api: tuple[TestClient, Issuer], sessions: sessionmaker[Session], database: str
) -> None:
    test_client, issuer = api
    answer = test_client.post("/v1/recipe-cards", json=card(), headers=token(issuer, "formula-maker", WRITER))
    stop = threading.Event()
    stop.set()
    assert render_worker.run(database_url(get_settings(), database), stop=stop) == 0
    assert status(sessions, answer.json()["id"]) == "queued"


def test_a_failing_step_is_logged_and_the_loop_goes_on(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, database: str
) -> None:
    stop = threading.Event()
    calls: list[int] = []

    def broken(*_: object) -> None:
        calls.append(1)
        if len(calls) == 2:
            stop.set()
        raise RuntimeError("database gone")

    monkeypatch.setattr(render_worker, "step", broken)
    with caplog.at_level(logging.INFO, logger="scripts.render_worker"):
        assert render_worker.run(database_url(get_settings(), database), stop=stop, idle=0) == 0
    events = [r.getMessage() for r in caplog.records if r.name == "scripts.render_worker"]
    assert events == [
        "render_worker_started",
        "render_worker_step_failed",
        "render_worker_step_failed",
        "render_worker_stopped",
    ]
