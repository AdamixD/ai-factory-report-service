"""The render worker's step on PostgreSQL and the Blob Storage emulator (US-06: FR-002..FR-004,
FR-008..FR-010, SC-004..SC-006; ADR-0002; T-03: FR-001..FR-004, SC-003)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import system_session
from app.core.blob import blob_store
from app.core.db import database_url
from app.core.logging import trace_id_var
from app.core.settings import get_settings
from app.generation import service as generation
from app.generation.service import Outcome, step
from app.reports import repository
from app.reports.creation import Rendered, make_available
from app.reports.models import Report, ReportFile, ReportInput
from app.reports.retention import GENERATION_BOUND
from app.reports.service import purge
from scripts import render_worker
from tests.blob_fakes import FailingStore, has_blob
from tests.oidc_issuer import Issuer
from tests.recipe_card_data import card
from tests.report_requests import WRITER, client, drop_queue, token

pytestmark = pytest.mark.db

TRACE = "4bf92f3577b34da6a3ce929d0e0e4736"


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


def accept(api: TestClient, issuer: Issuer, **headers: str) -> uuid.UUID:
    """A recipe card accepted through the API and left queued."""
    answer = api.post(
        "/v1/recipe-cards", json=card(), headers={**token(issuer, "formula-maker", WRITER), **headers}
    )
    assert answer.status_code == 202, answer.text
    return uuid.UUID(answer.json()["id"])


def row(sessions: sessionmaker[Session], uid: uuid.UUID) -> tuple[Report, bool, bool]:
    """The report, whether its input is kept and whether its file exists."""
    with sessions() as session:
        report = session.scalars(select(Report).where(Report.report_uid == uid)).one()
        kept = session.get(ReportInput, report.report_key) is not None
        has_file = session.get(ReportFile, report.report_key) is not None
        return report, kept, has_file


def accepted_earlier(sessions: sessionmaker[Session], uid: uuid.UUID, by: timedelta) -> None:
    with sessions() as session:
        session.execute(
            update(Report).where(Report.report_uid == uid).values(acceptance_ts=Report.acceptance_ts - by)
        )
        session.commit()


def clock_after(calls: int, later: datetime) -> Callable[[], datetime]:
    """The current time for the first `calls` calls, then `later`."""
    count = 0

    def now() -> datetime:
        nonlocal count
        count += 1
        return datetime.now(UTC) if count <= calls else later

    return now


def test_a_report_reads_generating_while_it_is_rendered(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    uid = accept(api, issuer)
    seen: list[str] = []
    render = generation.RENDERERS["recipe_card"]

    def watching(input_json: dict[str, Any], version: int, at: datetime) -> Rendered:
        answer = api.get(f"/v1/reports/{uid}", headers=token(issuer, "formula-maker", ["Report.Reader"]))
        seen.append(answer.json()["reportStatusCode"])
        return render(input_json, version, at)

    monkeypatch.setitem(generation.RENDERERS, "recipe_card", watching)
    assert step(sessions) is Outcome.AVAILABLE
    assert seen == ["generating"]


def test_the_report_is_rendered_with_the_template_version_of_its_acceptance(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    uid = accept(api, issuer)
    with sessions() as session:  # a newer version became current after the acceptance
        session.execute(update(Report).where(Report.report_uid == uid).values(template_version_num="1"))
        session.commit()
    versions: list[int] = []
    render = generation.RENDERERS["recipe_card"]

    def spying(input_json: dict[str, Any], version: int, at: datetime) -> Rendered:
        versions.append(version)
        return render(input_json, version, at)

    monkeypatch.setitem(generation.RENDERERS, "recipe_card", spying)
    assert step(sessions) is Outcome.AVAILABLE
    assert versions == [1]
    report, kept, has_file = row(sessions, uid)
    assert (report.report_status_code, report.template_version_num, kept, has_file) == (
        "available",
        "1",
        False,
        True,
    )


def test_two_workers_never_take_the_same_report(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    first, second = accept(api, issuer), accept(api, issuer)
    now = datetime.now(UTC)
    with sessions() as one, sessions() as two:
        system_session(one)
        system_session(two)
        taken_by_one = repository.claim_next(one, now)
        taken_by_two = repository.claim_next(two, now)
        assert taken_by_one is not None
        assert taken_by_two is not None
        assert {taken_by_one.report_uid, taken_by_two.report_uid} == {first, second}
        with sessions() as three:
            system_session(three)
            assert repository.claim_next(three, now) is None  # both locked, none left
        one.commit()
        two.commit()


def test_the_oldest_accepted_report_is_rendered_first(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    newer, older = accept(api, issuer), accept(api, issuer)
    accepted_earlier(sessions, older, timedelta(seconds=10))
    assert step(sessions) is Outcome.AVAILABLE
    assert row(sessions, older)[0].report_status_code == "available"
    assert row(sessions, newer)[0].report_status_code == "queued"


def test_a_report_past_its_bound_is_recorded_failed_and_never_rendered(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    uid = accept(api, issuer)
    accepted_earlier(sessions, uid, GENERATION_BOUND)
    assert step(sessions) is Outcome.IDLE
    report, kept, has_file = row(sessions, uid)
    assert (report.report_status_code, report.error_code, kept, has_file) == (
        "failed",
        "generation_timeout",
        False,
        False,
    )
    assert report.failure_ts == report.acceptance_ts + GENERATION_BOUND


def test_a_rendering_that_ends_past_the_bound_fails_with_a_timeout(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    uid = accept(api, issuer)
    late = datetime.now(UTC) + GENERATION_BOUND + timedelta(seconds=1)
    assert step(sessions, clock_after(3, late)) is Outcome.FAILED
    report, kept, has_file = row(sessions, uid)
    assert (report.report_status_code, report.error_code, kept, has_file) == (
        "failed",
        "generation_timeout",
        False,
        False,
    )
    assert report.failure_ts == report.acceptance_ts + GENERATION_BOUND


def test_a_report_recorded_failed_while_it_was_rendered_stays_failed(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    uid = accept(api, issuer)
    render = generation.RENDERERS["recipe_card"]

    def overtaken(input_json: dict[str, Any], version: int, at: datetime) -> Rendered:
        with sessions() as session:  # the purge runs past the bound while this worker renders
            system_session(session)
            purge(session, datetime.now(UTC) + GENERATION_BOUND)
            session.commit()
        return render(input_json, version, at)

    monkeypatch.setitem(generation.RENDERERS, "recipe_card", overtaken)
    assert step(sessions) is Outcome.SKIPPED
    report, kept, has_file = row(sessions, uid)
    assert (report.report_status_code, report.error_code, kept, has_file) == (
        "failed",
        "generation_timeout",
        False,
        False,
    )


class TraceCapture(logging.Handler):
    """Each entry's event, its fields and the trace ID current when it was logged."""

    def __init__(self) -> None:
        super().__init__()
        self.entries: list[tuple[str, str | None, dict[str, Any]]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.entries.append((record.getMessage(), trace_id_var.get(), dict(record.__dict__)))


def test_rendering_logs_carry_the_accepting_trace_id_and_the_times_but_no_input(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    uid = accept(api, issuer, traceparent=f"00-{TRACE}-00f067aa0ba902b7-01")
    outcomes: list[Outcome] = []
    entries = captured(lambda: outcomes.append(step(sessions)))
    assert outcomes == [Outcome.AVAILABLE]
    events = [event for event, _, _ in entries if event.startswith("report_generation")]
    assert events == ["report_generation_started", "report_generation_finished"]
    assert {trace for event, trace, _ in entries if event.startswith("report_generation")} == {TRACE}
    finished = entries[-1][2]
    assert finished["report_uid"] == str(uid)
    assert finished["report_type_code"] == "recipe_card"
    assert finished["consumer"] == "formula-maker"
    assert (finished["outcome"], finished["error_code"], finished["page_cnt"]) == ("available", None, 1)
    assert finished["queue_ms"] >= 0
    assert finished["generation_ms"] >= 0
    logged = str(entries)
    assert "KN-07" not in logged
    assert "Phenoxyethanol" not in logged
    assert trace_id_var.get() is None


def captured(run: Callable[[], object]) -> list[tuple[str, str | None, dict[str, Any]]]:
    """The entries of the application's loggers while `run` runs."""
    capture = TraceCapture()
    logger = logging.getLogger("app")
    logger.addHandler(capture)
    logger.setLevel(logging.INFO)
    try:
        run()
    finally:
        logger.removeHandler(capture)
        logger.setLevel(logging.NOTSET)
    return capture.entries


@pytest.mark.parametrize(("status", "queue_ms"), [("queued", 120_000), ("generating", None)])
def test_a_report_recorded_failed_with_a_timeout_logs_its_end_under_its_trace_id(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], status: str, queue_ms: int | None
) -> None:
    uid = accept(api, issuer, traceparent=f"00-{TRACE}-00f067aa0ba902b7-01")
    with sessions() as session:
        session.execute(update(Report).where(Report.report_uid == uid).values(report_status_code=status))
        session.commit()
    accepted_earlier(sessions, uid, GENERATION_BOUND)
    entries = captured(lambda: step(sessions))
    ends = [(trace, fields) for event, trace, fields in entries if event == "report_generation_finished"]
    assert len(ends) == 1
    trace, fields = ends[0]
    assert trace == TRACE
    assert (fields["report_uid"], fields["consumer"], fields["report_type_code"]) == (
        str(uid),
        "formula-maker",
        "recipe_card",
    )
    assert (fields["outcome"], fields["error_code"], fields["queue_ms"]) == (
        "failed",
        "generation_timeout",
        queue_ms,
    )


def test_an_overtaken_rendering_logs_no_second_end(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    accept(api, issuer)
    render = generation.RENDERERS["recipe_card"]

    def overtaken(input_json: dict[str, Any], version: int, at: datetime) -> Rendered:
        with sessions() as session:
            system_session(session)
            purge(session, datetime.now(UTC) + GENERATION_BOUND)
            session.commit()
        return render(input_json, version, at)

    monkeypatch.setitem(generation.RENDERERS, "recipe_card", overtaken)
    entries = captured(lambda: step(sessions))
    ends = [fields for event, _, fields in entries if event == "report_generation_finished"]
    assert [(end["outcome"], end["error_code"]) for end in ends] == [("failed", "generation_timeout")]
    assert "report_generation_discarded" in [event for event, _, _ in entries]


def test_the_file_expires_7_days_after_it_was_stored_not_after_the_generation_time(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    """FR-24, BR-08: the 7 days run from availability, a few seconds after the time printed on the file."""
    uid = accept(api, issuer)
    started = datetime.now(UTC)
    stored = started + timedelta(seconds=5)
    times = iter([started, started, started, stored])
    assert step(sessions, lambda: next(times)) is Outcome.AVAILABLE
    report, _, _ = row(sessions, uid)
    assert report.generation_ts == started
    assert report.expiry_ts == stored + timedelta(days=7)


def test_a_finish_that_fails_logs_the_report_under_its_trace_id_and_never_the_sql_values(
    api: TestClient,
    issuer: Issuer,
    sessions: sessionmaker[Session],
    database: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-009, NFR-11: the worker's engine hides SQL parameters, so a failing statement never quotes
    a value of the report (here a file name the check refuses, standing in for the input or file)."""
    uid = accept(api, issuer, traceparent=f"00-{TRACE}-00f067aa0ba902b7-01")
    available = make_available

    def refused(report: Report, *args: Any) -> None:
        available(report, *args)
        report.file_name = "SECRET-VALUE-" * 20  # over 200 characters: varchar(200) refuses it as too long

    monkeypatch.setattr(generation, "make_available", refused)
    texts: list[str] = []

    class Everything(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            failure = logging.Formatter().formatException(record.exc_info) if record.exc_info else ""
            texts.append(f"{record.getMessage()} {record.__dict__} {failure}")

    handler = Everything()
    logging.getLogger().addHandler(handler)
    try:
        entries = captured(lambda: render_worker.run(database_url(get_settings(), database), once=True))
    finally:
        logging.getLogger().removeHandler(handler)
    aborted = [(trace, fields) for event, trace, fields in entries if event == "report_generation_aborted"]
    assert len(aborted) == 1
    assert aborted[0][0] == TRACE
    assert aborted[0][1]["report_uid"] == str(uid)
    assert "render_worker_step_failed" in " ".join(texts)
    assert "SECRET-VALUE" not in " ".join(texts)


def test_the_file_is_stored_as_the_reports_blob(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    """T-03 story 1, scenario 1: the blob `<reportId>.pdf` holds the file, the row only its name."""
    uid = accept(api, issuer)
    assert step(sessions) is Outcome.AVAILABLE
    with sessions() as session:
        report = session.scalars(select(Report).where(Report.report_uid == uid)).one()
        stored = session.get_one(ReportFile, report.report_key)
    assert stored.blob_name == f"{uid}.pdf"
    chunks = blob_store().open(stored.blob_name)
    assert chunks is not None
    assert len(b"".join(chunks)) == report.file_size_cnt


def test_a_refused_upload_fails_the_report_at_once_without_a_retry(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], caplog: pytest.LogCaptureFixture
) -> None:
    """T-03 story 2, scenario 1 (Q2, SC-003): generation_failed in the same step, input deleted."""
    uid = accept(api, issuer)
    with caplog.at_level(logging.WARNING, logger="app.generation.service"):
        assert step(sessions, store=FailingStore("put")) is Outcome.FAILED
    report, kept, has_file = row(sessions, uid)
    assert (report.report_status_code, report.error_code, kept, has_file) == (
        "failed",
        "generation_failed",
        False,
        False,
    )
    errors = [r for r in caplog.records if r.getMessage() == "report_file_store_error"]
    assert [(r.__dict__["report_uid"], r.__dict__["error_type"]) for r in errors] == [
        (str(uid), "ServiceRequestError")
    ]
    assert step(sessions) is Outcome.IDLE  # nothing is retried


def test_the_blob_of_a_report_failed_meanwhile_is_deleted(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    """T-03 FR-004: the purge failed the report while it was rendered; no row names the blob."""
    uid = accept(api, issuer)
    render = generation.RENDERERS["recipe_card"]

    def overtaken(input_json: dict[str, Any], version: int, at: datetime) -> Rendered:
        with sessions() as session:
            system_session(session)
            purge(session, datetime.now(UTC) + GENERATION_BOUND)
            session.commit()
        return render(input_json, version, at)

    monkeypatch.setitem(generation.RENDERERS, "recipe_card", overtaken)
    assert step(sessions) is Outcome.SKIPPED
    assert not has_blob(uid)


def test_a_blob_that_cannot_be_deleted_again_is_logged_and_left_to_the_lifecycle_rule(
    api: TestClient,
    issuer: Issuer,
    sessions: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """T-03 edge case: the clean-up is best effort; the report's outcome stands."""
    uid = accept(api, issuer)
    late = datetime.now(UTC) + GENERATION_BOUND + timedelta(seconds=1)
    with caplog.at_level(logging.WARNING, logger="app.generation.service"):
        assert step(sessions, clock_after(3, late), store=FailingStore("delete")) is Outcome.FAILED
    entries = [r for r in caplog.records if r.getMessage() == "report_file_discard_error"]
    assert [(r.__dict__["report_uid"], r.__dict__["error_type"]) for r in entries] == [
        (str(uid), "ServiceRequestError")
    ]
    report, _, has_file = row(sessions, uid)
    assert (report.error_code, has_file) == ("generation_timeout", False)
    assert has_blob(uid)  # an orphan nothing reads
    blob_store().delete(f"{uid}.pdf")


def test_the_blob_of_a_rendering_past_its_bound_is_deleted(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session]
) -> None:
    uid = accept(api, issuer)
    late = datetime.now(UTC) + GENERATION_BOUND + timedelta(seconds=1)
    assert step(sessions, clock_after(3, late)) is Outcome.FAILED
    assert not has_blob(uid)


def test_the_blob_of_a_finish_that_fails_is_deleted(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    uid = accept(api, issuer)
    available = make_available

    def refused(report: Report, *args: Any) -> None:
        available(report, *args)
        report.file_name = "x" * 201  # varchar(200) refuses it, so the commit fails

    monkeypatch.setattr(generation, "make_available", refused)
    with pytest.raises(Exception, match="value too long"):
        step(sessions)
    assert not has_blob(uid)


def test_a_file_over_the_limit_is_never_uploaded(
    api: TestClient, issuer: Issuer, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    """T-03 FR-002, BR-13: the size check comes before the upload."""
    uid = accept(api, issuer)
    monkeypatch.setattr(generation, "REPORT_FILE_LIMIT", 10)
    assert (
        step(sessions, store=FailingStore("put")) is Outcome.FAILED
    )  # a put would fail as generation_failed
    report, _, _ = row(sessions, uid)
    assert report.error_code == "file_too_large"
    assert not has_blob(uid)
