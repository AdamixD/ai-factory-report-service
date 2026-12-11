"""POST /v1/recipe-cards end to end on PostgreSQL, rendered by the worker's steps (US-02: FR-18,
FR-19, NFR-03; US-06: FR-21, FR-25, NFR-09..NFR-11)."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import system_session, user_key
from app.generation import service as generation
from app.generation.service import Outcome
from app.rendering import pdf
from app.reports.models import Consumer, Report, ReportFile, ReportInput
from tests.oidc_issuer import Issuer
from tests.recipe_card_data import card, full_card, long_card, text_of
from tests.report_requests import client, drop_queue, render_all, stored_bytes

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
    drop_queue(sessions)
    with client(app, sessions, issuer) as test_client:
        yield test_client


def token(issuer: Issuer, subject: str, roles: list[str], **claims: object) -> dict[str, str]:
    profile = issuer.profile
    return issuer.bearer(**{profile.subject: subject, profile.roles: roles, **claims})


def reports(sessions: sessionmaker[Session]) -> int:
    with sessions() as session:
        return session.scalar(select(func.count()).select_from(Report)) or 0


def read(api: TestClient, issuer: Issuer, report_id: str) -> dict[str, Any]:
    answer = api.get(f"/v1/reports/{report_id}", headers=token(issuer, "formula-maker", ["Report.Reader"]))
    assert answer.status_code == 200, answer.text
    body: dict[str, Any] = answer.json()
    return body


def kept_inputs(sessions: sessionmaker[Session]) -> int:
    with sessions() as session:
        return session.scalar(select(func.count()).select_from(ReportInput)) or 0


def test_a_writer_gets_202_with_a_queued_report_and_the_worker_renders_it(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    answer = api.post(PATH, json=card(), headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 202, answer.text
    body = answer.json()
    accepted = datetime.fromisoformat(body.pop("acceptanceTs"))
    assert body == {
        "id": body["id"],
        "reportTypeCode": "recipe_card",
        "formatCode": "pdf",
        "templateVersionNum": "2",
        "reportStatusCode": "queued",
        "generationTs": None,
        "expiryTs": None,
        "pageCnt": None,
        "fileName": "KN-07_v3.pdf",
        "errorCode": None,
    }
    assert answer.headers["Location"] == f"/v1/reports/{body['id']}"
    assert kept_inputs(sessions) == 1

    assert render_all(sessions) == [Outcome.AVAILABLE]
    rendered = read(api, issuer, body["id"])
    assert rendered["reportStatusCode"] == "available"
    assert rendered["pageCnt"] == 1
    assert rendered["errorCode"] is None
    generated = datetime.fromisoformat(rendered["generationTs"])
    assert generated >= accepted
    assert (
        timedelta(days=7)
        <= datetime.fromisoformat(rendered["expiryTs"]) - generated
        < timedelta(days=7, minutes=1)
    )  # from availability (FR-24)
    assert kept_inputs(sessions) == 0
    with sessions() as session:
        report = session.scalars(select(Report).where(Report.report_uid == body["id"])).one()
        consumer = session.get_one(Consumer, report.consumer_key)
        stored = session.get_one(ReportFile, report.report_key)
        assert consumer.subject_id == "formula-maker"
        assert report.audit_create_by_consumer_key == consumer.consumer_key
        assert stored.audit_create_by_consumer_key == user_key(system_session(session))
        assert stored.blob_name == f"{report.report_uid}.pdf"  # the report's ID, never its file name (T-03)
        content = stored_bytes(stored.blob_name)
        assert report.file_size_cnt == len(content)
        assert "Nr receptury KN-07 Wersja 3" in text_of(content)


def test_a_consumer_is_recorded_once(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    for _ in range(2):
        assert api.post(PATH, json=card(), headers=token(issuer, "repeat-maker", WRITER)).status_code == 202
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
        assert render_all(sessions) == [Outcome.AVAILABLE]
    assert answer.status_code == 202, answer.text
    assert answer.json()["templateVersionNum"] == "2"
    with sessions() as session:
        report = session.scalars(select(Report).where(Report.report_uid == answer.json()["id"])).one()
        text = text_of(stored_bytes(session.get_one(ReportFile, report.report_key).blob_name))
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


def test_a_file_over_the_limit_ends_the_report_failed_and_stores_nothing(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(generation, "REPORT_FILE_LIMIT", 1000)
    answer = api.post(PATH, json=card(), headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 202, answer.text
    assert render_all(sessions) == [Outcome.FAILED]
    failed = read(api, issuer, answer.json()["id"])
    assert (failed["reportStatusCode"], failed["errorCode"]) == ("failed", "file_too_large")
    assert (failed["generationTs"], failed["expiryTs"], failed["pageCnt"]) == (None, None, None)
    assert kept_inputs(sessions) == 0
    with sessions() as session:
        report = session.scalars(select(Report).where(Report.report_uid == answer.json()["id"])).one()
        assert session.get(ReportFile, report.report_key) is None


def test_a_failed_rendering_ends_the_report_failed_and_logs_no_message(
    api: TestClient,
    issuer: Issuer,
    sessions: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail(*_: object) -> None:
        raise RuntimeError("Pango is missing for KN-07")

    monkeypatch.setattr(pdf, "render", fail)
    answer = api.post(PATH, json=card(), headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 202, answer.text
    with caplog.at_level("INFO"):
        assert render_all(sessions) == [Outcome.FAILED]
    failed = read(api, issuer, answer.json()["id"])
    assert (failed["reportStatusCode"], failed["errorCode"]) == ("failed", "generation_failed")
    assert kept_inputs(sessions) == 0
    errors = [r for r in caplog.records if r.getMessage() == "report_rendering_error"]
    assert [getattr(r, "error_type", None) for r in errors] == ["RuntimeError"]
    logged = " ".join(f"{record.getMessage()} {record.__dict__}" for record in caplog.records)
    assert "Pango is missing" not in logged
    assert "KN-07" not in logged


def test_acceptance_answers_in_under_300_ms_at_the_95th_percentile(api: TestClient, issuer: Issuer) -> None:
    """SC-001 (NFR-10): acceptance never renders; after one warm-up request, as a running instance."""
    headers = token(issuer, "formula-maker", WRITER)
    assert api.post(PATH, json=card(), headers=headers).status_code == 202
    times = []
    for _ in range(20):
        time.sleep(0.06)  # stay within the request limit of 20 per second (NFR-02)
        started = time.perf_counter()
        answer = api.post(PATH, json=long_card(150), headers=headers)
        times.append(time.perf_counter() - started)
        assert answer.status_code == 202, answer.text
    assert sorted(times)[18] < 0.3


def test_a_five_page_card_is_available_within_30_seconds_of_acceptance(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    """SC-002 (NFR-09) for one report with a worker running."""
    answer = api.post(PATH, json=long_card(150), headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 202, answer.text
    assert render_all(sessions) == [Outcome.AVAILABLE]
    rendered = read(api, issuer, answer.json()["id"])
    assert rendered["pageCnt"] >= 5
    assert datetime.now(UTC) - datetime.fromisoformat(rendered["acceptanceTs"]) < timedelta(seconds=30)


def test_a_nul_character_in_a_text_is_refused_with_422_and_logs_no_input(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], caplog: pytest.LogCaptureFixture
) -> None:
    """The input is stored as JSON, which refuses NUL (SQLSTATE 22P05): an invalid request, as a NUL
    in the code (22021) always was; the error never quotes the input (NFR-11)."""
    before = reports(sessions)
    with caplog.at_level("DEBUG"):
        answer = api.post(
            PATH, json=card(name="Krem\u0000 Anna"), headers=token(issuer, "formula-maker", WRITER)
        )
    assert answer.status_code == 422, answer.text
    assert [error["code"] for error in answer.json()["errors"]] == ["text_invalid"]
    assert reports(sessions) == before
    logged = " ".join(f"{record.getMessage()} {record.__dict__}" for record in caplog.records)
    assert "Anna" not in logged
    assert "Phenoxyethanol" not in logged


@pytest.mark.parametrize(("version", "printed"), [(1, False), (2, True)])
def test_a_report_is_rendered_with_the_template_version_recorded_at_acceptance(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], version: int, printed: bool
) -> None:
    """BR-05: version 1 has no optional details (FR-20), version 2 prints them."""
    answer = api.post(PATH, json=full_card(), headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 202, answer.text
    with sessions() as session:  # as if the version had been current at acceptance
        session.execute(
            update(Report)
            .where(Report.report_uid == answer.json()["id"])
            .values(template_version_num=str(version))
        )
        session.commit()
    assert render_all(sessions) == [Outcome.AVAILABLE]
    with sessions() as session:
        report = session.scalars(select(Report).where(Report.report_uid == answer.json()["id"])).one()
        text = text_of(stored_bytes(session.get_one(ReportFile, report.report_key).blob_name))
    assert ("Zatwierdził: Anna Nowak" in text) is printed
