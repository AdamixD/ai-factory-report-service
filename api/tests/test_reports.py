"""A report's state from the time (app/reports/retention.py; US-03, US-06, US-07: FR-23, FR-24,
FR-25, BR-08, BR-15)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.reports.models import Report
from app.reports.retention import (
    GENERATION_BOUND,
    GENERATION_TIMEOUT,
    RECORD_RETENTION,
    RETENTION,
    Reading,
    State,
    read,
)

EXPIRY = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
ACCEPTED = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
TICK = timedelta(microseconds=1)


def rendered(expiry: datetime = EXPIRY, status: str = "available") -> Report:
    return Report(report_status_code=status, acceptance_ts=expiry - RETENTION, expiry_ts=expiry)


def pending(status: str) -> Report:
    return Report(report_status_code=status, acceptance_ts=ACCEPTED)


def failed(at: datetime, code: str = "generation_failed") -> Report:
    return Report(report_status_code="failed", acceptance_ts=at, failure_ts=at, error_code=code)


def test_the_bound_is_120_seconds_retention_7_days_and_the_record_one_year_more() -> None:
    assert timedelta(seconds=120) == GENERATION_BOUND
    assert timedelta(days=7) == RETENTION
    assert timedelta(days=365) == RECORD_RETENTION


def test_a_report_is_available_until_its_expiry_time() -> None:
    assert read(rendered(), EXPIRY - RETENTION) == Reading(State.AVAILABLE)
    assert read(rendered(), EXPIRY - TICK) == Reading(State.AVAILABLE)


@pytest.mark.parametrize("status", ["available", "expired"])
def test_a_report_is_expired_from_its_expiry_time_on(status: str) -> None:
    assert read(rendered(status=status), EXPIRY) == Reading(State.EXPIRED)
    assert read(rendered(status=status), EXPIRY + RECORD_RETENTION - TICK) == Reading(State.EXPIRED)


def test_a_report_is_deleted_one_year_after_its_expiry() -> None:
    assert read(rendered(), EXPIRY + RECORD_RETENTION).state is State.DELETED
    assert read(rendered(), EXPIRY + RECORD_RETENTION * 3).state is State.DELETED


@pytest.mark.parametrize("status", ["queued", "generating"])
def test_a_pending_report_keeps_its_state_until_its_bound(status: str) -> None:
    assert read(pending(status), ACCEPTED) == Reading(State(status))
    assert read(pending(status), ACCEPTED + GENERATION_BOUND - TICK) == Reading(State(status))


@pytest.mark.parametrize("status", ["queued", "generating"])
def test_a_pending_report_reads_failed_with_a_timeout_from_its_bound_on(status: str) -> None:
    timed_out = Reading(State.FAILED, GENERATION_TIMEOUT)
    assert read(pending(status), ACCEPTED + GENERATION_BOUND) == timed_out
    assert read(pending(status), ACCEPTED + GENERATION_BOUND + RECORD_RETENTION - TICK) == timed_out
    assert read(pending(status), ACCEPTED + GENERATION_BOUND + RECORD_RETENTION).state is State.DELETED


@pytest.mark.parametrize("code", ["generation_timeout", "file_too_large", "generation_failed"])
def test_a_failed_report_reads_failed_with_its_code_for_one_year(code: str) -> None:
    assert read(failed(ACCEPTED, code), ACCEPTED) == Reading(State.FAILED, code)
    assert read(failed(ACCEPTED, code), ACCEPTED + RECORD_RETENTION - TICK) == Reading(State.FAILED, code)
    assert read(failed(ACCEPTED, code), ACCEPTED + RECORD_RETENTION).state is State.DELETED
