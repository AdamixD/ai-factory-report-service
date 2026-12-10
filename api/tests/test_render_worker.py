"""The render worker command `python -m scripts.render_worker` (US-06: FR-011, FR-012; ADR-0002)."""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import database_url
from app.core.settings import get_settings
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


def test_a_stop_ends_the_loop_after_the_current_step(
    api: tuple[TestClient, Issuer], sessions: sessionmaker[Session], database: str
) -> None:
    test_client, issuer = api
    answer = test_client.post("/v1/recipe-cards", json=card(), headers=token(issuer, "formula-maker", WRITER))
    stop = threading.Event()
    worker = threading.Thread(
        target=render_worker.run,
        args=(database_url(get_settings(), database),),
        kwargs={"stop": stop, "idle": 0.05},
    )
    worker.start()
    for _ in range(200):
        if status(sessions, answer.json()["id"]) == "available":
            break
        stop.wait(0.05)
    stop.set()
    worker.join(timeout=10)
    assert not worker.is_alive()
    assert status(sessions, answer.json()["id"]) == "available"


def test_a_stopped_worker_takes_no_report(
    api: tuple[TestClient, Issuer], sessions: sessionmaker[Session], database: str
) -> None:
    test_client, issuer = api
    answer = test_client.post("/v1/recipe-cards", json=card(), headers=token(issuer, "formula-maker", WRITER))
    stop = threading.Event()
    stop.set()
    assert render_worker.run(database_url(get_settings(), database), stop=stop) == 0
    assert status(sessions, answer.json()["id"]) == "queued"


def test_a_failing_step_is_logged_and_the_worker_goes_on(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, database: str
) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("database gone")

    monkeypatch.setattr(render_worker, "step", broken)
    with caplog.at_level(logging.INFO, logger="scripts.render_worker"):
        assert render_worker.run(database_url(get_settings(), database), once=True) == 0
    events = [r.getMessage() for r in caplog.records if r.name == "scripts.render_worker"]
    assert events == ["render_worker_started", "render_worker_step_failed", "render_worker_stopped"]
