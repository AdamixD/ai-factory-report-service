"""A report's state from the time (app/reports/retention.py; US-03, US-07: FR-24, BR-08)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.reports.retention import RECORD_RETENTION, RETENTION, State, state

EXPIRY = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
TICK = timedelta(microseconds=1)


def test_retention_is_7_days_and_the_record_one_year_more() -> None:
    assert timedelta(days=7) == RETENTION
    assert timedelta(days=365) == RECORD_RETENTION


def test_a_report_is_available_until_its_expiry_time() -> None:
    assert state(EXPIRY, EXPIRY - RETENTION) is State.AVAILABLE
    assert state(EXPIRY, EXPIRY - TICK) is State.AVAILABLE


def test_a_report_is_expired_from_its_expiry_time_on() -> None:
    assert state(EXPIRY, EXPIRY) is State.EXPIRED
    assert state(EXPIRY, EXPIRY + RECORD_RETENTION - TICK) is State.EXPIRED


def test_a_report_is_deleted_one_year_after_its_expiry() -> None:
    assert state(EXPIRY, EXPIRY + RECORD_RETENTION) is State.DELETED
    assert state(EXPIRY, EXPIRY + RECORD_RETENTION * 3) is State.DELETED
