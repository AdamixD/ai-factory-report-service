"""POST /v1/recipe-cards end to end on PostgreSQL (US-02: SC-001..SC-003, FR-18, FR-19, NFR-01, NFR-03)."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import get_validator
from app.core.db import get_session
from app.recipe_cards import service
from app.rendering import pdf
from app.reports.models import Consumer, Report, ReportFile
from tests.oidc_issuer import Issuer
from tests.recipe_card_data import card, full_card, long_card, text_of

pytestmark = pytest.mark.db

PATH = "/v1/recipe-cards"
WRITER = ["RecipeCard.Writer", "Report.Reader"]  # formula-maker (contracts/idp.yaml)
BLADE_MAKER = ["BillOfMaterials.Writer", "Report.Reader"]
PROBLEM = "application/problem+json"


@pytest.fixture
def issuer() -> Issuer:
    return Issuer()


@pytest.fixture
def sessions(db_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=db_engine, expire_on_commit=False)


@pytest.fixture
def api(app: FastAPI, sessions: sessionmaker[Session], issuer: Issuer) -> Iterator[TestClient]:
    def session() -> Iterator[Session]:
        with sessions() as value:
            yield value

    validator = issuer.validator()
    app.dependency_overrides[get_session] = session
    app.dependency_overrides[get_validator] = lambda: validator
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def token(issuer: Issuer, subject: str, roles: list[str], **claims: object) -> dict[str, str]:
    profile = issuer.profile
    return issuer.bearer(**{profile.subject: subject, profile.roles: roles, **claims})


def reports(sessions: sessionmaker[Session]) -> int:
    with sessions() as session:
        return session.scalar(select(func.count()).select_from(Report)) or 0


def test_a_writer_creates_the_card_and_its_file_is_stored(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    answer = api.post(PATH, json=card(), headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert body["reportTypeCode"] == "recipe_card"
    assert body["formatCode"] == "pdf"
    assert body["templateVersionNum"] == "2"
    assert body["reportStatusCode"] == "available"
    assert body["pageCnt"] == 1
    assert body["fileName"] == "KN-07_v3.pdf"
    generated = datetime.fromisoformat(body["generationTs"])
    assert datetime.fromisoformat(body["expiryTs"]) - generated == timedelta(days=30)
    assert answer.headers["Location"] == f"/v1/reports/{body['id']}"
    with sessions() as session:
        report = session.scalars(select(Report).where(Report.report_uid == body["id"])).one()
        consumer = session.get_one(Consumer, report.consumer_key)
        stored = session.get_one(ReportFile, report.report_key)
        assert consumer.subject_id == "formula-maker"
        assert report.audit_create_by_consumer_key == consumer.consumer_key
        assert stored.audit_create_by_consumer_key == consumer.consumer_key
        assert report.file_size_cnt == len(stored.file_bin)
        assert "Nr receptury KN-07 Wersja 3" in text_of(stored.file_bin)


def test_a_consumer_is_recorded_once(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    for _ in range(2):
        assert api.post(PATH, json=card(), headers=token(issuer, "repeat-maker", WRITER)).status_code == 201
    with sessions() as session:
        found = session.scalars(select(Consumer).where(Consumer.subject_id == "repeat-maker")).all()
        assert len(found) == 1


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, 401),
        ({"Authorization": "Bearer not-a-token"}, 401),
        ("unsigned", 401),
        ("expired", 401),
        ("blade-maker", 403),
        ("no-roles", 403),
    ],
)
def test_only_a_writer_creates_a_card(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], headers: Any, status: int
) -> None:
    if headers == "unsigned":
        headers = {"Authorization": f"Bearer {issuer.unsigned(roles=WRITER)}"}
    elif headers == "expired":
        headers = token(issuer, "formula-maker", WRITER, exp=int(time.time()) - 600)
    elif headers == "blade-maker":
        headers = token(issuer, "blade-maker", BLADE_MAKER)
    elif headers == "no-roles":
        headers = token(issuer, "no-roles", [])
    before = reports(sessions)
    answer = api.post(PATH, json=card(), headers=headers)
    assert answer.status_code == status
    assert answer.headers["content-type"].startswith(PROBLEM)
    assert reports(sessions) == before


def item(**changes: Any) -> dict[str, Any]:
    data = card()
    data["phases"][0]["items"][1].update(changes)
    return data


@pytest.mark.parametrize(
    ("data", "pointer", "code"),
    [
        (card(locale="pl-PL"), "/locale", "extra_forbidden"),
        (item(trade_name="Gliceryna"), "/phases/0/items/1/trade_name", "extra_forbidden"),
        (item(percent=5), "/phases/0/items/1/percent", "decimal_string_type"),
        (item(percent="5,00"), "/phases/0/items/1/percent", "decimal_string_pattern"),
        (item(percent="q.s."), "/phases/0/items/1/percent", "decimal_string_pattern"),
        (item(percent="4.99"), "/phases", "shares-not-100"),
        (card(batchSize={"value": 5, "unit": "kg"}), "/batchSize/value", "decimal_string_type"),
        (card(approvedAt=20261014), "/approvedAt", "date_type"),
    ],
)
def test_invalid_input_names_the_field(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], data: Any, pointer: str, code: str
) -> None:
    before = reports(sessions)
    answer = api.post(PATH, json=data, headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 422, answer.text
    assert answer.headers["content-type"].startswith(PROBLEM)
    assert [{"pointer": error["pointer"], "code": error["code"]} for error in answer.json()["errors"]] == [
        {"pointer": pointer, "code": code}
    ]
    assert reports(sessions) == before


def test_a_card_with_every_detail_prints_them_and_logs_none(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("DEBUG"):
        answer = api.post(PATH, json=full_card(), headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 201, answer.text
    assert answer.json()["templateVersionNum"] == "2"
    with sessions() as session:
        report = session.scalars(select(Report).where(Report.report_uid == answer.json()["id"])).one()
        text = text_of(session.get_one(ReportFile, report.report_key).file_bin)
    assert "Zatwierdził: Anna Nowak" in text
    assert "Wersja nieaktualna \N{EN DASH} zastąpiona wersją 4" in text
    assert "Odchylenia Dotyczy Opis" in text
    assert "RM-A01" in text
    logged = " ".join(f"{record.getMessage()} {record.__dict__}" for record in caplog.records)
    assert "Anna Nowak" not in logged
    assert "Phenoxyethanol" not in logged


@pytest.mark.parametrize(
    ("data", "pointer", "code"),
    [
        (card(approverName=""), "/approverName", "string_too_short"),
        (card(supersededBy="v" * 51), "/supersededBy", "string_too_long"),
        (card(deviations=[{"subject": "s"}]), "/deviations/0/description", "missing"),
        (
            card(deviations=[{"subject": "s", "description": "d", "rule": "x"}]),
            "/deviations/0/rule",
            "extra_forbidden",
        ),
        (item(rawMaterialCode=7), "/phases/0/items/1/rawMaterialCode", "string_type"),
    ],
)
def test_an_invalid_detail_is_refused_and_creates_no_report(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], data: Any, pointer: str, code: str
) -> None:
    before = reports(sessions)
    answer = api.post(PATH, json=data, headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 422, answer.text
    assert answer.headers["content-type"].startswith(PROBLEM)
    assert [{"pointer": error["pointer"], "code": error["code"]} for error in answer.json()["errors"]] == [
        {"pointer": pointer, "code": code}
    ]
    assert reports(sessions) == before


def test_a_body_over_1_mb_is_refused_with_413(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    before = reports(sessions)
    data = card(name="x" * (1024 * 1024))
    answer = api.post(PATH, json=data, headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 413
    assert answer.headers["content-type"].startswith(PROBLEM)
    assert reports(sessions) == before


def test_a_file_over_the_limit_is_refused_and_not_stored(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "REPORT_FILE_LIMIT", 1000)
    before = reports(sessions)
    answer = api.post(PATH, json=card(), headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 422
    assert answer.json()["code"] == "file-too-large"
    assert reports(sessions) == before


def test_a_failed_rendering_creates_no_report(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        raise RuntimeError("Pango is missing")

    monkeypatch.setattr(pdf, "render", fail)
    before = reports(sessions)
    answer = api.post(PATH, json=card(), headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 500
    assert set(answer.json()) == {"type", "title", "status", "trace_id"}
    assert reports(sessions) == before


def test_a_five_page_card_is_created_in_under_3_seconds(api: TestClient, issuer: Issuer) -> None:
    """SC-002 (NFR-01): after one warm-up request, as a running instance serves them."""
    headers = token(issuer, "formula-maker", WRITER)
    assert api.post(PATH, json=card(), headers=headers).status_code == 201
    started = time.perf_counter()
    answer = api.post(PATH, json=long_card(150), headers=headers)
    elapsed = time.perf_counter() - started
    assert answer.status_code == 201, answer.text
    assert answer.json()["pageCnt"] >= 5
    assert elapsed < 3.0
