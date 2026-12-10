"""GET /v1/reports/{reportId} and its file end to end on PostgreSQL (US-03: FR-03, FR-04, FR-12,
FR-18, FR-19; spec Q2, Q3; US-07: FR-24)."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import system_session
from app.core.auth import get_validator
from app.core.db import get_session
from app.reports.models import Report, ReportFile
from app.reports.retention import RECORD_RETENTION, RETENTION
from app.reports.service import purge
from tests.oidc_issuer import Issuer
from tests.recipe_card_data import card

pytestmark = pytest.mark.db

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


def token(issuer: Issuer, subject: str, roles: list[str]) -> dict[str, str]:
    profile = issuer.profile
    return issuer.bearer(**{profile.subject: subject, profile.roles: roles})


def create(api: TestClient, issuer: Issuer, subject: str = "formula-maker") -> dict[str, Any]:
    answer = api.post("/v1/recipe-cards", json=card(), headers=token(issuer, subject, WRITER))
    assert answer.status_code == 201, answer.text
    body: dict[str, Any] = answer.json()
    return body


def age(sessions: sessionmaker[Session], report_id: str, by: timedelta) -> None:
    """Move the report's generation and expiry into the past by `by`."""
    with sessions() as session:
        session.execute(
            update(Report)
            .where(Report.report_uid == uuid.UUID(report_id))
            .values(generation_ts=Report.generation_ts - by, expiry_ts=Report.expiry_ts - by)
        )
        session.commit()


def run_purge(sessions: sessionmaker[Session]) -> None:
    with sessions() as session:
        system_session(session)
        purge(session, datetime.now(UTC))
        session.commit()


def test_the_owner_reads_the_metadata_it_got_at_creation(api: TestClient, issuer: Issuer) -> None:
    created = create(api, issuer)
    answer = api.get(
        f"/v1/reports/{created['id']}", headers=token(issuer, "formula-maker", ["Report.Reader"])
    )
    assert answer.status_code == 200, answer.text
    assert answer.json() == created
    assert answer.headers["Cache-Control"] == "no-store"


def test_the_owner_downloads_the_stored_file(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    created = create(api, issuer)
    answer = api.get(
        f"/v1/reports/{created['id']}/file", headers=token(issuer, "formula-maker", ["Report.Reader"])
    )
    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"] == "application/pdf"
    assert answer.headers["Content-Disposition"] == 'attachment; filename="KN-07_v3.pdf"'
    assert answer.headers["Cache-Control"] == "no-store"
    with sessions() as session:
        stored = session.scalars(
            select(ReportFile.file_bin)
            .join(Report, Report.report_key == ReportFile.report_key)
            .where(Report.report_uid == uuid.UUID(created["id"]))
        ).one()
    assert answer.content == stored


def test_a_csv_report_is_downloaded_as_text_csv(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    created = create(api, issuer)
    with sessions() as session:
        session.execute(
            update(Report)
            .where(Report.report_uid == uuid.UUID(created["id"]))
            .values(
                report_type_code="bill_of_materials", format_code="csv", page_cnt=None, file_name="cfg_v1.csv"
            )
        )
        session.commit()
    answer = api.get(
        f"/v1/reports/{created['id']}/file", headers=token(issuer, "formula-maker", ["Report.Reader"])
    )
    assert answer.status_code == 200
    assert answer.headers["content-type"].startswith("text/csv")
    assert answer.headers["Content-Disposition"] == 'attachment; filename="cfg_v1.csv"'


@pytest.mark.parametrize("suffix", ["", "/file"])
def test_another_consumers_report_answers_like_an_unknown_one(
    api: TestClient, issuer: Issuer, suffix: str
) -> None:
    created = create(api, issuer)
    other = token(issuer, "blade-maker", BLADE_MAKER)
    foreign = api.get(f"/v1/reports/{created['id']}{suffix}", headers=other)
    unknown = api.get(f"/v1/reports/{uuid.uuid4()}{suffix}", headers=other)
    assert foreign.status_code == unknown.status_code == 404
    assert foreign.headers["content-type"].startswith(PROBLEM)
    assert foreign.json() == unknown.json()
    assert foreign.json()["code"] == "report-not-found"


@pytest.mark.parametrize("suffix", ["", "/file"])
@pytest.mark.parametrize(
    ("who", "status"), [("none", 401), ("invalid", 401), ("writer-only", 403), ("no-roles", 403)]
)
def test_only_a_reader_reads(api: TestClient, issuer: Issuer, suffix: str, who: str, status: int) -> None:
    created = create(api, issuer)
    headers = {
        "none": {},
        "invalid": {"Authorization": "Bearer not-a-token"},
        "writer-only": token(issuer, "formula-maker", ["RecipeCard.Writer"]),
        "no-roles": token(issuer, "formula-maker", []),
    }[who]
    answer = api.get(f"/v1/reports/{created['id']}{suffix}", headers=headers)
    assert answer.status_code == status
    assert answer.headers["content-type"].startswith(PROBLEM)


def test_a_report_serves_its_file_until_7_days_after_it_became_available(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    created = create(api, issuer)
    age(sessions, created["id"], RETENTION - timedelta(minutes=1))
    reader = token(issuer, "formula-maker", ["Report.Reader"])
    metadata = api.get(f"/v1/reports/{created['id']}", headers=reader)
    assert metadata.json()["reportStatusCode"] == "available"
    assert api.get(f"/v1/reports/{created['id']}/file", headers=reader).status_code == 200


@pytest.mark.parametrize("purged", [False, True])
def test_an_expired_report_keeps_its_metadata_not_its_file(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], purged: bool
) -> None:
    created = create(api, issuer)
    age(sessions, created["id"], RETENTION)
    if purged:
        run_purge(sessions)
    reader = token(issuer, "formula-maker", ["Report.Reader"])
    metadata = api.get(f"/v1/reports/{created['id']}", headers=reader)
    assert metadata.status_code == 200
    assert metadata.json()["reportStatusCode"] == "expired"
    file = api.get(f"/v1/reports/{created['id']}/file", headers=reader)
    assert file.status_code == 410
    assert file.headers["content-type"].startswith(PROBLEM)
    assert file.json()["code"] == "report-expired"


@pytest.mark.parametrize("purged", [False, True])
@pytest.mark.parametrize("suffix", ["", "/file"])
def test_a_report_one_year_past_its_expiry_is_gone(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], purged: bool, suffix: str
) -> None:
    created = create(api, issuer)
    age(sessions, created["id"], RETENTION + RECORD_RETENTION)
    if purged:
        run_purge(sessions)
    answer = api.get(
        f"/v1/reports/{created['id']}{suffix}", headers=token(issuer, "formula-maker", ["Report.Reader"])
    )
    assert answer.status_code == 404
    assert answer.json()["code"] == "report-not-found"


def test_a_read_writes_nothing(api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]) -> None:
    created = create(api, issuer)
    age(sessions, created["id"], RETENTION)
    api.get(f"/v1/reports/{created['id']}", headers=token(issuer, "formula-maker", ["Report.Reader"]))
    with sessions() as session:
        report = session.scalars(select(Report).where(Report.report_uid == uuid.UUID(created["id"]))).one()
        assert report.report_status_code == "available"
        assert session.get(ReportFile, report.report_key) is not None


@pytest.mark.parametrize("suffix", ["", "/file"])
def test_a_report_id_that_is_no_uuid_is_refused(api: TestClient, issuer: Issuer, suffix: str) -> None:
    answer = api.get(
        f"/v1/reports/not-a-uuid{suffix}", headers=token(issuer, "formula-maker", ["Report.Reader"])
    )
    assert answer.status_code == 422
    assert answer.headers["content-type"].startswith(PROBLEM)
    assert [error["pointer"] for error in answer.json()["errors"]] == ["/reportId"]


def test_each_read_logs_its_outcome_and_no_contents(
    api: TestClient, issuer: Issuer, caplog: pytest.LogCaptureFixture
) -> None:
    created = create(api, issuer)
    reader = token(issuer, "formula-maker", ["Report.Reader"])
    with caplog.at_level(logging.INFO, logger="app.reports.service"):
        api.get(f"/v1/reports/{created['id']}", headers=reader)
        api.get(f"/v1/reports/{created['id']}/file", headers=reader)
        api.get(f"/v1/reports/{uuid.uuid4()}", headers=reader)
    reads = [r for r in caplog.records if r.name == "app.reports.service"]
    entries = [(r.getMessage(), getattr(r, "report_uid", None), getattr(r, "outcome", None)) for r in reads]
    assert len(entries) == 3
    assert entries[0] == ("report_read", created["id"], 200)
    assert entries[1] == ("report_file_read", created["id"], 200)
    assert entries[2][0] == "report_read"
    assert entries[2][2] == 404
    logged = json.dumps([vars(r) for r in reads], default=str)
    assert "KN-07" not in logged
