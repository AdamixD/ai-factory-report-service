"""Retention of reports (FR-24, BR-08): when a report expires and when its record is deleted.

A read computes a report's state from the time, so its answer holds whether or not the purge
(`scripts/purge_reports.py`) has run yet; only the purge writes the stored status and deletes.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum

RETENTION = timedelta(days=7)
"""BR-08: a report's file expires 7 days after it became available, its generation time."""
RECORD_RETENTION = timedelta(days=365)
"""BR-08: a report's record is deleted one year after the report expired."""


class State(StrEnum):
    AVAILABLE = "available"
    EXPIRED = "expired"
    DELETED = "deleted"


def state(expiry_ts: datetime, now: datetime) -> State:
    """The report's state at `now`: expired from its expiry time on, deleted one year later."""
    if expiry_ts + RECORD_RETENTION <= now:
        return State.DELETED
    if expiry_ts <= now:
        return State.EXPIRED
    return State.AVAILABLE
