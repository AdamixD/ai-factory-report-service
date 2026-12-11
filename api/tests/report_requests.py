"""Requests to the report API for the end-to-end tests marked `db` (US-03, US-06, US-07): a client
on a given database with the test issuer's tokens, a recipe card created through it, and the render
worker's steps run in process until the queue is empty."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from weakref import WeakKeyDictionary

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import get_validator
from app.core.blob import blob_store
from app.core.db import get_session
from app.generation.service import Outcome, step
from app.reports.models import Report
from app.reports.retention import PENDING
from tests.oidc_issuer import Issuer
from tests.recipe_card_data import card

WRITER = ["RecipeCard.Writer", "Report.Reader"]  # formula-maker (contracts/idp.yaml)

DATABASES: WeakKeyDictionary[TestClient, sessionmaker[Session]] = WeakKeyDictionary()
"""The database of each client made by `client`, so `create` can render what it created."""


@contextmanager
def client(app: FastAPI, sessions: sessionmaker[Session], issuer: Issuer) -> Iterator[TestClient]:
    """A test client whose requests use `sessions` and accept the tokens of `issuer`."""

    def session() -> Iterator[Session]:
        with sessions() as value:
            yield value

    validator = issuer.validator()
    app.dependency_overrides[get_session] = session
    app.dependency_overrides[get_validator] = lambda: validator
    with TestClient(app, raise_server_exceptions=False) as test_client:
        DATABASES[test_client] = sessions
        yield test_client


def drop_queue(sessions: sessionmaker[Session]) -> None:
    """Delete the reports other tests left queued or generating, so the worker's steps of a test
    render only that test's reports (the test database is shared by the session)."""
    with sessions() as session:
        session.execute(delete(Report).where(Report.report_status_code.in_(PENDING)))
        session.commit()


def render_all(sessions: sessionmaker[Session]) -> list[Outcome]:
    """Run worker steps until no queued report is left; the outcome of each report rendered."""
    outcomes: list[Outcome] = []
    while (outcome := step(sessions)) is not Outcome.IDLE:
        outcomes.append(outcome)
    return outcomes


def token(issuer: Issuer, subject: str, roles: list[str]) -> dict[str, str]:
    profile = issuer.profile
    return issuer.bearer(**{profile.subject: subject, profile.roles: roles})


def create(api: TestClient, issuer: Issuer, subject: str = "formula-maker") -> dict[str, Any]:
    """A recipe card of `subject`, accepted through the API and rendered; its metadata is returned."""
    headers = token(issuer, subject, WRITER)
    answer = api.post("/v1/recipe-cards", json=card(), headers=headers)
    assert answer.status_code == 202, answer.text
    assert answer.json()["reportStatusCode"] == "queued"
    render_all(DATABASES[api])
    read = api.get(answer.headers["Location"], headers=token(issuer, subject, ["Report.Reader"]))
    assert read.status_code == 200, read.text
    body: dict[str, Any] = read.json()
    assert body["reportStatusCode"] == "available", body
    return body


def stored_bytes(blob_name: str) -> bytes:
    """The bytes of the blob `blob_name` in the session's container of report files (T-03)."""
    chunks = blob_store().open(blob_name)
    assert chunks is not None, f"no blob {blob_name}"
    return b"".join(chunks)
