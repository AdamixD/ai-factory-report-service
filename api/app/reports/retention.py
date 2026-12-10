"""A report's state at a moment (FR-23, FR-24, FR-25; BR-08, BR-15): the time bound and retention.

A read computes a report's state from its stored status and its times, so its answer holds whether
or not the worker (`scripts/render_worker.py`) or the purge (`scripts/purge_reports.py`) has
recorded the change yet; only they write the stored status and delete.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from app.reports.models import Report

GENERATION_BOUND = timedelta(seconds=120)
"""BR-15: a report still queued or generating this long after its acceptance fails (US-06 Q1)."""
RETENTION = timedelta(days=7)
"""BR-08: a report's file expires 7 days after its generation time, when it was rendered."""
RECORD_RETENTION = timedelta(days=365)
"""BR-08: a report's record is deleted one year after the report expired or failed."""

GENERATION_TIMEOUT = "generation_timeout"
"""FR-25: the report was not rendered within its time bound."""
FILE_TOO_LARGE = "file_too_large"
"""BR-13: the rendered file is over 10 MB."""
GENERATION_FAILED = "generation_failed"
"""FR-25: rendering ended in any other error."""


class State(StrEnum):
    QUEUED = "queued"
    GENERATING = "generating"
    AVAILABLE = "available"
    FAILED = "failed"
    EXPIRED = "expired"
    DELETED = "deleted"


PENDING = (State.QUEUED.value, State.GENERATING.value)
"""The stored statuses of a report whose input is still kept (NFR-11)."""


@dataclass(frozen=True)
class Reading:
    """A report's state at a moment and, for a failed report, why it failed."""

    state: State
    error_code: str | None = None


def deadline(acceptance_ts: datetime) -> datetime:
    """When a report accepted at `acceptance_ts` fails if it is still queued or generating."""
    return acceptance_ts + GENERATION_BOUND


def read(report: Report, now: datetime) -> Reading:
    """The state of `report` at `now`."""
    status = report.report_status_code
    if status in PENDING:
        timed_out = deadline(report.acceptance_ts)
        if timed_out + RECORD_RETENTION <= now:
            return Reading(State.DELETED)
        if timed_out <= now:
            return Reading(State.FAILED, GENERATION_TIMEOUT)
        return Reading(State(status))
    if status == State.FAILED:
        assert report.failure_ts is not None
        if report.failure_ts + RECORD_RETENTION <= now:
            return Reading(State.DELETED)
        return Reading(State.FAILED, report.error_code)
    assert report.expiry_ts is not None
    if report.expiry_ts + RECORD_RETENTION <= now:
        return Reading(State.DELETED)
    if report.expiry_ts <= now:
        return Reading(State.EXPIRED)
    return Reading(State.AVAILABLE)
