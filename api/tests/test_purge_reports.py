"""The purge on PostgreSQL and the Blob Storage emulator (US-03 story 3, US-07 story 2, US-06 story 2,
T-03 story 3: FR-24, FR-25, BR-08, BR-15)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import system_session, user_key
from app.core.blob import BlobStore, BlobStoreError, blob_store
from app.core.db import database_url
from app.core.settings import get_settings
from app.reports.models import Report, ReportFile, ReportInput
from app.reports.retention import GENERATION_BOUND, RECORD_RETENTION, RETENTION
from app.reports.service import purge
from app.request_limit.models import RequestCount
from app.request_limit.repository import count_call, system_user_key
from scripts import purge_reports

pytestmark = pytest.mark.db

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


@pytest.fixture
def sessions(db_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=db_engine, expire_on_commit=False)


def add(sessions: sessionmaker[Session], expiry: datetime) -> uuid.UUID:
    """A report of the system user with its file in its blob, expiring at `expiry`."""
    uid = uuid.uuid4()
    blob_store().put(f"{uid}.pdf", b"pdf", "application/pdf")
    with sessions() as session:
        system_session(session)
        report = Report(
            report_uid=uid,
            consumer_key=user_key(session),
            report_type_code="recipe_card",
            format_code="pdf",
            template_version_num="1",
            acceptance_ts=expiry - RETENTION,
            report_status_code="available",
            generation_ts=expiry - RETENTION,
            expiry_ts=expiry,
            page_cnt=1,
            file_name="KN-07_v3.pdf",
            file_size_cnt=3,
            file=ReportFile(blob_name=f"{uid}.pdf"),
        )
        session.add(report)
        session.commit()
        return report.report_uid


def add_pending(sessions: sessionmaker[Session], status: str, accepted: datetime) -> uuid.UUID:
    """A queued or generating report of the system user with its input, accepted at `accepted`."""
    with sessions() as session:
        system_session(session)
        report = Report(
            consumer_key=user_key(session),
            report_type_code="recipe_card",
            format_code="pdf",
            template_version_num="1",
            acceptance_ts=accepted,
            report_status_code=status,
            file_name="KN-07_v3.pdf",
            input=ReportInput(input_json={"code": "KN-07"}, trace_id="0" * 31 + "1"),
        )
        session.add(report)
        session.commit()
        return report.report_uid


def add_failed(sessions: sessionmaker[Session], failed_at: datetime) -> uuid.UUID:
    """A failed report of the system user, failed at `failed_at`."""
    with sessions() as session:
        system_session(session)
        report = Report(
            consumer_key=user_key(session),
            report_type_code="recipe_card",
            format_code="pdf",
            template_version_num="1",
            acceptance_ts=failed_at,
            report_status_code="failed",
            file_name="KN-07_v3.pdf",
            error_code="generation_failed",
            failure_ts=failed_at,
        )
        session.add(report)
        session.commit()
        return report.report_uid


def stored(sessions: sessionmaker[Session], uid: uuid.UUID) -> tuple[str, str | None, datetime | None, bool]:
    """The stored status, error code, failure time and whether the input is still kept."""
    with sessions() as session:
        report = session.scalars(select(Report).where(Report.report_uid == uid)).one()
        kept = session.get(ReportInput, report.report_key) is not None
        return report.report_status_code, report.error_code, report.failure_ts, kept


def generated(sessions: sessionmaker[Session], at: datetime) -> uuid.UUID:
    """A report of the system user with a file, generated (and available) at `at`."""
    return add(sessions, at + RETENTION)


def found(sessions: sessionmaker[Session], uid: uuid.UUID) -> tuple[str, bool] | None:
    """The stored status and whether the file exists; None when the record is deleted."""
    with sessions() as session:
        report = session.scalars(select(Report).where(Report.report_uid == uid)).one_or_none()
        if report is None:
            return None
        return report.report_status_code, session.get(ReportFile, report.report_key) is not None


def run(sessions: sessionmaker[Session], now: datetime) -> tuple[int, int, int]:
    with sessions() as session:
        system_session(session)
        result = purge(session, now)
        session.commit()
    return result.records, len(result.blob_names), result.expired


def has_blob(uid: uuid.UUID) -> bool:
    return blob_store().open(f"{uid}.pdf") is not None


def test_the_purge_applies_retention_and_a_second_run_changes_nothing(
    sessions: sessionmaker[Session],
) -> None:
    available = add(sessions, NOW + timedelta(days=1))
    expired_now = add(sessions, NOW)
    expired = add(sessions, NOW - timedelta(days=10))
    last_day = add(sessions, NOW - RECORD_RETENTION + timedelta(seconds=1))
    gone = add(sessions, NOW - RECORD_RETENTION)

    assert run(sessions, NOW) == (1, 4, 3)  # the files of the 3 expired reports and of the deleted record
    assert [has_blob(uid) for uid in (available, expired_now, expired, last_day, gone)] == [
        True,
        False,
        False,
        False,
        False,
    ]
    assert found(sessions, available) == ("available", True)
    assert found(sessions, expired_now) == ("expired", False)
    assert found(sessions, expired) == ("expired", False)
    assert found(sessions, last_day) == ("expired", False)
    assert found(sessions, gone) is None

    assert run(sessions, NOW) == (0, 0, 0)


def test_the_purge_expires_a_report_7_days_after_it_became_available(
    sessions: sessionmaker[Session],
) -> None:
    seven_days = generated(sessions, NOW - timedelta(days=7))
    under_seven_days = generated(sessions, NOW - timedelta(days=7) + timedelta(seconds=1))

    assert run(sessions, NOW) == (0, 1, 1)
    assert found(sessions, seven_days) == ("expired", False)
    assert found(sessions, under_seven_days) == ("available", True)


def test_the_purge_records_the_system_user_as_the_updater(sessions: sessionmaker[Session]) -> None:
    uid = add(sessions, NOW - timedelta(days=1))
    run(sessions, NOW)
    with sessions() as session:
        system_session(session)
        report = session.scalars(select(Report).where(Report.report_uid == uid)).one()
        assert report.audit_update_by_consumer_key == user_key(session)


def test_the_command_purges_and_exits_0(sessions: sessionmaker[Session], database: str) -> None:
    uid = add(sessions, NOW - timedelta(days=1))
    assert purge_reports.run(database_url(get_settings(), database)) == 0
    assert found(sessions, uid) == ("expired", False)


def test_the_command_logs_a_failure_and_exits_1(caplog: pytest.LogCaptureFixture) -> None:
    unreachable = database_url(get_settings()).set(host="127.0.0.1", port=1, database="none")
    with caplog.at_level(logging.ERROR, logger="scripts.purge_reports"):
        assert purge_reports.run(unreachable) == 1
    assert [r.getMessage() for r in caplog.records if r.name == "scripts.purge_reports"] == [
        "reports_purge_failed"
    ]


@pytest.mark.parametrize("status", ["queued", "generating"])
def test_the_purge_fails_a_report_past_its_bound_and_deletes_its_input(
    sessions: sessionmaker[Session], status: str
) -> None:
    accepted = NOW - GENERATION_BOUND
    late = add_pending(sessions, status, accepted)
    in_time = add_pending(sessions, status, accepted + timedelta(seconds=1))
    with sessions() as session:
        system_session(session)
        assert len(purge(session, NOW).timed_out) == 1
        session.commit()
    assert stored(sessions, late) == ("failed", "generation_timeout", NOW, False)
    assert stored(sessions, in_time) == (status, None, None, True)


def test_the_purge_deletes_a_failed_report_one_year_after_it_failed(sessions: sessionmaker[Session]) -> None:
    gone = add_failed(sessions, NOW - RECORD_RETENTION)
    last_day = add_failed(sessions, NOW - RECORD_RETENTION + timedelta(seconds=1))
    assert run(sessions, NOW) == (1, 0, 0)
    assert found(sessions, gone) is None
    assert found(sessions, last_day) == ("failed", False)


def test_the_purge_deletes_request_counts_older_than_a_minute_and_logs_how_many(
    sessions: sessionmaker[Session], caplog: pytest.LogCaptureFixture
) -> None:
    """T-02 (ADR-0003): counts of seconds more than a minute before the purge's time go, the others stay."""
    with sessions() as session:
        system = system_user_key(session)
        count_call(session, "purge-current", system)
        count_call(session, "purge-old", system)
        session.commit()
        window = session.scalar(select(RequestCount.window_ts).where(RequestCount.subject_id == "purge-old"))
        assert window is not None
        session.execute(
            update(RequestCount)
            .where(RequestCount.subject_id == "purge-old")
            .values(window_ts=window - timedelta(minutes=2))
        )
        session.commit()
        old = session.scalar(
            select(func.count())
            .select_from(RequestCount)
            .where(RequestCount.window_ts < window - timedelta(minutes=1))
        )
    with caplog.at_level(logging.INFO, logger="app.reports.service"):
        run(sessions, window)
        run(sessions, window)
    deleted = [
        r.__dict__["request_counts_deleted"] for r in caplog.records if r.getMessage() == "reports_purged"
    ]
    assert deleted == [old, 0]
    with sessions() as session:
        left = set(
            session.scalars(select(RequestCount.subject_id).where(RequestCount.subject_id.like("purge-%")))
        )
    assert left == {"purge-current"}


def test_the_purge_tolerates_a_blob_already_gone(sessions: sessionmaker[Session]) -> None:
    """T-03 story 3, scenario 2: the file's record goes even when its blob is missing."""
    uid = add(sessions, NOW - timedelta(days=1))
    blob_store().delete(f"{uid}.pdf")
    run(sessions, NOW)
    assert found(sessions, uid) == ("expired", False)


class BrokenStore(BlobStore):
    """A store that cannot be reached."""

    def __init__(self) -> None:
        super().__init__(get_settings())

    def delete(self, name: str) -> None:
        raise BlobStoreError("delete: ServiceRequestError")


def test_a_store_that_fails_rolls_the_purge_back_and_the_next_run_repeats_it(
    sessions: sessionmaker[Session],
) -> None:
    """T-03 edge case: nothing changes in the database, so the next run deletes the same files."""
    uid = add(sessions, NOW - timedelta(days=1))
    with sessions() as session:
        system_session(session)
        with pytest.raises(BlobStoreError):
            purge(session, NOW, BrokenStore())
    assert found(sessions, uid) == ("available", True)
    assert has_blob(uid)
    run(sessions, NOW)
    assert found(sessions, uid) == ("expired", False)
    assert not has_blob(uid)
