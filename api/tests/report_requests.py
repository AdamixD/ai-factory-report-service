"""Requests to the report API for the end-to-end tests marked `db` (US-03, US-07): a client on a
given database with the test issuer's tokens, and a recipe card created through it."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import get_validator
from app.core.db import get_session
from tests.oidc_issuer import Issuer
from tests.recipe_card_data import card

WRITER = ["RecipeCard.Writer", "Report.Reader"]  # formula-maker (contracts/idp.yaml)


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
        yield test_client


def token(issuer: Issuer, subject: str, roles: list[str]) -> dict[str, str]:
    profile = issuer.profile
    return issuer.bearer(**{profile.subject: subject, profile.roles: roles})


def create(api: TestClient, issuer: Issuer, subject: str = "formula-maker") -> dict[str, Any]:
    """A recipe card of `subject`, created through the API; its metadata is returned."""
    answer = api.post("/v1/recipe-cards", json=card(), headers=token(issuer, subject, WRITER))
    assert answer.status_code == 201, answer.text
    body: dict[str, Any] = answer.json()
    return body
