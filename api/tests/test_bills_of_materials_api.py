"""POST /v1/bills-of-materials end to end on PostgreSQL (US-04: SC-001..SC-005, FR-18, FR-19, NFR-03)."""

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
from app.rendering.formats import day_iso
from app.reports.models import Consumer, Report, ReportFile
from tests.bom_data import bom, expected_file, line, single
from tests.oidc_issuer import Issuer

pytestmark = pytest.mark.db

PATH = "/v1/bills-of-materials"
BLADE_MAKER = ["BillOfMaterials.Writer", "Report.Reader"]  # blade-maker (contracts/idp.yaml)
FORMULA_MAKER = ["RecipeCard.Writer", "Report.Reader"]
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


def test_a_writer_creates_the_bill_and_its_file_is_the_reference(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    headers = token(issuer, "blade-maker", BLADE_MAKER)
    answer = api.post(PATH, json=bom(), headers=headers)
    assert answer.status_code == 201, answer.text
    body = answer.json()
    assert body["reportTypeCode"] == "bill_of_materials"
    assert body["formatCode"] == "csv"
    assert body["templateVersionNum"] == "1"
    assert body["reportStatusCode"] == "available"
    assert body["pageCnt"] is None
    assert body["fileName"] == "cfg-0042.csv"
    generated = datetime.fromisoformat(body["generationTs"])
    assert datetime.fromisoformat(body["expiryTs"]) - generated == timedelta(days=30)
    assert answer.headers["Location"] == f"/v1/reports/{body['id']}"

    metadata = api.get(answer.headers["Location"], headers=headers)
    assert metadata.status_code == 200
    assert metadata.json()["formatCode"] == "csv"
    assert metadata.json()["pageCnt"] is None

    download = api.get(f"{answer.headers['Location']}/file", headers=headers)
    assert download.status_code == 200
    assert download.headers["content-type"] == "text/csv; charset=utf-8"
    assert download.headers["content-disposition"] == 'attachment; filename="cfg-0042.csv"'
    assert download.content == expected_file(day_iso(generated))

    with sessions() as session:
        report = session.scalars(select(Report).where(Report.report_uid == body["id"])).one()
        consumer = session.get_one(Consumer, report.consumer_key)
        stored = session.get_one(ReportFile, report.report_key)
        assert consumer.subject_id == "blade-maker"
        assert report.file_size_cnt == len(stored.file_bin) == len(download.content)


def test_a_line_value_that_is_not_qty_times_cost_is_accepted(api: TestClient, issuer: Issuer) -> None:
    data = single(qty=3, unitCost="1.00", lineValue="2.00")
    answer = api.post(PATH, json=data, headers=token(issuer, "blade-maker", BLADE_MAKER))
    assert answer.status_code == 201, answer.text


def test_two_hundred_lines_are_written_within_the_generation_time(
    api: TestClient, issuer: Issuer, caplog: pytest.LogCaptureFixture
) -> None:
    data = bom(lines=[line(description='Ostrze; "Pro" =1')] * 200, totalValue="620.00")
    started = time.perf_counter()
    with caplog.at_level("DEBUG"):
        answer = api.post(PATH, json=data, headers=token(issuer, "blade-maker", BLADE_MAKER))
    assert time.perf_counter() - started < 3  # NFR-01, SC-005
    assert answer.status_code == 201, answer.text
    logged = " ".join(f"{record.getMessage()} {record.__dict__}" for record in caplog.records)
    assert "report_created" in logged
    assert "Ostrze" not in logged  # BR-09, NFR-05: no text, part number or amount of the input
    assert "HN-200" not in logged
    assert "Premium 5" not in logged
    assert "620.00" not in logged
    assert "620,00" not in logged


@pytest.mark.parametrize(
    ("data", "pointer", "code"),
    [
        (bom(totalValue="4.95"), "/totalValue", "total-not-sum-of-lines"),
        (bom(type="bom"), "/type", "extra_forbidden"),
        (single(quantity=1), "/lines/0/quantity", "extra_forbidden"),
        (single(unitCost=3.1), "/lines/0/unitCost", "decimal_string_type"),
        (single(unitCost="3.105"), "/lines/0/unitCost", "decimal_string_pattern"),
        (single(componentType="spring"), "/lines/0/componentType", "literal_error"),
        (single(qty="1"), "/lines/0/qty", "int_type"),
        (bom(currency="eur"), "/currency", "string_pattern_mismatch"),
        (bom(lines=[]), "/lines", "too_short"),
    ],
)
def test_invalid_input_names_the_field(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], data: Any, pointer: str, code: str
) -> None:
    before = reports(sessions)
    answer = api.post(PATH, json=data, headers=token(issuer, "blade-maker", BLADE_MAKER))
    assert answer.status_code == 422, answer.text
    assert answer.headers["content-type"].startswith(PROBLEM)
    assert [{"pointer": error["pointer"], "code": error["code"]} for error in answer.json()["errors"]] == [
        {"pointer": pointer, "code": code}
    ]
    assert reports(sessions) == before


def test_a_request_over_1_mb_is_refused(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    before = reports(sessions)
    answer = api.post(
        PATH,
        json=bom(configurationName="x" * (1024 * 1024)),
        headers=token(issuer, "blade-maker", BLADE_MAKER),
    )
    assert answer.status_code == 413
    assert reports(sessions) == before


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, 401),
        ({"Authorization": "Bearer not-a-token"}, 401),
        ("expired", 401),
        ("formula-maker", 403),
        ("no-roles", 403),
    ],
)
def test_only_a_writer_creates_a_bill(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], headers: Any, status: int
) -> None:
    if headers == "expired":
        headers = token(issuer, "blade-maker", BLADE_MAKER, exp=int(time.time()) - 600)
    elif headers == "formula-maker":
        headers = token(issuer, "formula-maker", FORMULA_MAKER)
    elif headers == "no-roles":
        headers = token(issuer, "no-roles", [])
    before = reports(sessions)
    answer = api.post(PATH, json=bom(), headers=headers)
    assert answer.status_code == status
    assert answer.headers["content-type"].startswith(PROBLEM)
    assert reports(sessions) == before


def test_another_consumer_cannot_read_the_bill(api: TestClient, issuer: Issuer) -> None:
    created = api.post(PATH, json=bom(), headers=token(issuer, "blade-maker", BLADE_MAKER))
    assert created.status_code == 201
    other = token(issuer, "formula-maker", FORMULA_MAKER)
    location = created.headers["Location"]
    assert api.get(location, headers=other).status_code == 404
    assert api.get(f"{location}/file", headers=other).status_code == 404
