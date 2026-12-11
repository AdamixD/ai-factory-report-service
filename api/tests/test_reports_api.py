"""GET /v1/reports/{reportId} and its file end to end on PostgreSQL and the Blob Storage emulator
(US-03: FR-03, FR-12, FR-18, FR-19; spec Q2, Q3; US-07: FR-24; US-06: FR-23, FR-25, FR-27; T-03:
FR-005, FR-006)."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import system_session
from app.core.blob import blob_store
from app.reports import service as report_service
from app.reports.models import Report, ReportFile
from app.reports.retention import GENERATION_BOUND, RECORD_RETENTION, RETENTION
from app.reports.service import purge
from tests.blob_fakes import FailingStore
from tests.oidc_issuer import Issuer
from tests.recipe_card_data import card
from tests.report_requests import WRITER, client, create, drop_queue, stored_bytes, token

pytestmark = pytest.mark.db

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
            select(ReportFile.blob_name)
            .join(Report, Report.report_key == ReportFile.report_key)
            .where(Report.report_uid == uuid.UUID(created["id"]))
        ).one()
    assert answer.content == stored_bytes(stored)
    assert answer.headers["Content-Length"] == str(len(answer.content))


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
    caplog.clear()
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


def accept(api: TestClient, issuer: Issuer) -> str:
    """A recipe card accepted through the API and left queued; its ID."""
    answer = api.post("/v1/recipe-cards", json=card(), headers=token(issuer, "formula-maker", WRITER))
    assert answer.status_code == 202, answer.text
    return str(answer.json()["id"])


def stored_as(sessions: sessionmaker[Session], report_id: str, **values: object) -> None:
    with sessions() as session:
        session.execute(update(Report).where(Report.report_uid == uuid.UUID(report_id)).values(**values))
        session.commit()


@pytest.mark.parametrize("status", ["queued", "generating"])
def test_the_file_of_a_report_not_rendered_yet_answers_409_not_ready(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], status: str
) -> None:
    report_id = accept(api, issuer)
    stored_as(sessions, report_id, report_status_code=status)
    reader = token(issuer, "formula-maker", ["Report.Reader"])
    assert api.get(f"/v1/reports/{report_id}", headers=reader).json()["reportStatusCode"] == status
    answer = api.get(f"/v1/reports/{report_id}/file", headers=reader)
    assert answer.status_code == 409
    assert answer.headers["content-type"].startswith(PROBLEM)
    assert answer.headers["Retry-After"] == "2"
    assert answer.json()["code"] == "report-not-ready"
    assert "KN-07" not in answer.text
    assert "Phenoxyethanol" not in answer.text


def test_the_file_of_a_failed_report_answers_409_failed_without_retry_after(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    report_id = accept(api, issuer)
    stored_as(
        sessions,
        report_id,
        report_status_code="failed",
        error_code="generation_failed",
        failure_ts=datetime.now(UTC),
    )
    reader = token(issuer, "formula-maker", ["Report.Reader"])
    metadata = api.get(f"/v1/reports/{report_id}", headers=reader).json()
    assert (metadata["reportStatusCode"], metadata["errorCode"]) == ("failed", "generation_failed")
    answer = api.get(f"/v1/reports/{report_id}/file", headers=reader)
    assert answer.status_code == 409
    assert answer.json()["code"] == "report-failed"
    assert "Retry-After" not in answer.headers
    assert "KN-07" not in answer.text


def test_a_report_past_its_bound_reads_failed_without_a_worker(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    report_id = accept(api, issuer)
    stored_as(sessions, report_id, acceptance_ts=datetime.now(UTC) - GENERATION_BOUND)
    reader = token(issuer, "formula-maker", ["Report.Reader"])
    metadata = api.get(f"/v1/reports/{report_id}", headers=reader).json()
    assert (metadata["reportStatusCode"], metadata["errorCode"]) == ("failed", "generation_timeout")
    assert api.get(f"/v1/reports/{report_id}/file", headers=reader).json()["code"] == "report-failed"
    with sessions() as session:  # a read never writes: the queued row and its input stay until recorded
        report = session.scalars(select(Report).where(Report.report_uid == uuid.UUID(report_id))).one()
        assert report.report_status_code == "queued"


@pytest.mark.parametrize("suffix", ["", "/file"])
@pytest.mark.parametrize("status", ["queued", "generating", "failed"])
def test_another_consumers_pending_or_failed_report_answers_like_an_unknown_one(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], suffix: str, status: str
) -> None:
    report_id = accept(api, issuer)
    if status == "failed":
        stored_as(
            sessions,
            report_id,
            report_status_code=status,
            error_code="generation_failed",
            failure_ts=datetime.now(UTC),
        )
    else:
        stored_as(sessions, report_id, report_status_code=status)
    answer = api.get(f"/v1/reports/{report_id}{suffix}", headers=token(issuer, "blade-maker", BLADE_MAKER))
    assert answer.status_code == 404


def test_an_available_report_whose_blob_is_missing_answers_500_and_logs_it(
    api: TestClient, issuer: Issuer, caplog: pytest.LogCaptureFixture
) -> None:
    """T-03 Q3: a server error with a bare problem, and one error entry for operations."""
    created = create(api, issuer)
    blob_store().delete(f"{created['id']}.pdf")
    with caplog.at_level(logging.INFO):
        answer = api.get(
            f"/v1/reports/{created['id']}/file", headers=token(issuer, "formula-maker", ["Report.Reader"])
        )
    assert answer.status_code == 500
    assert answer.headers["content-type"] == "application/problem+json"
    assert set(answer.json()) <= {"type", "title", "status", "trace_id"}  # GR-ERR-004
    missing = [r for r in caplog.records if r.getMessage() == "report_file_missing"]
    assert [(r.levelname, r.__dict__["report_uid"]) for r in missing] == [("ERROR", created["id"])]
    read = api.get(f"/v1/reports/{created['id']}", headers=token(issuer, "formula-maker", ["Report.Reader"]))
    assert read.json()["reportStatusCode"] == "available"  # the metadata needs no store


def test_a_report_that_expires_while_its_blob_is_fetched_answers_410(
    api: TestClient, issuer: Issuer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T-03 story 2, scenario 3: the purge deleted the blob between the read of the row and the fetch."""
    created = create(api, issuer)
    blob_store().delete(f"{created['id']}.pdf")
    later = datetime.now(UTC) + timedelta(days=8)
    calls = iter([datetime.now(UTC), later])

    class Moving(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:  # type: ignore[override]
            return next(calls)

    monkeypatch.setattr(report_service, "datetime", Moving)
    answer = api.get(
        f"/v1/reports/{created['id']}/file", headers=token(issuer, "formula-maker", ["Report.Reader"])
    )
    assert answer.status_code == 410
    assert answer.json()["code"] == "report-expired"


def test_a_download_while_the_store_is_unreachable_answers_500_and_the_metadata_still_reads(
    app: FastAPI, api: TestClient, issuer: Issuer
) -> None:
    """T-03 edge case: a 500 problem as for an unreachable database; getReport needs no store."""
    created = create(api, issuer)
    reader = token(issuer, "formula-maker", ["Report.Reader"])
    app.dependency_overrides[blob_store] = lambda: FailingStore("open")
    try:
        answer = api.get(f"/v1/reports/{created['id']}/file", headers=reader)
        read = api.get(f"/v1/reports/{created['id']}", headers=reader)
    finally:
        del app.dependency_overrides[blob_store]
    assert answer.status_code == 500
    assert set(answer.json()) <= {"type", "title", "status", "trace_id"}
    assert read.status_code == 200
    assert read.json()["reportStatusCode"] == "available"


def test_an_available_report_without_its_size_answers_500_and_logs_it(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], caplog: pytest.LogCaptureFixture
) -> None:
    """R2-2: a broken row (BR-07) is logged like a missing blob."""
    created = create(api, issuer)
    stored_as(sessions, created["id"], file_size_cnt=None)
    with caplog.at_level(logging.INFO):
        answer = api.get(
            f"/v1/reports/{created['id']}/file", headers=token(issuer, "formula-maker", ["Report.Reader"])
        )
    assert answer.status_code == 500
    assert [r.__dict__["report_uid"] for r in caplog.records if r.getMessage() == "report_file_missing"] == [
        created["id"]
    ]
