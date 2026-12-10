"""Queries of the request limit's counts (NFR-02, ADR-0003): the only module that touches `request_cnt`."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.audit import SYSTEM_SUBJECT
from app.reports.models import Consumer
from app.request_limit.models import RequestCount

COUNT_RETENTION = timedelta(minutes=1)
"""How long a second's count is kept: the purge deletes the older ones (ADR-0003)."""


def count_call(session: Session, subject: str) -> int:
    """Count one call of `subject` in the current second of the database clock and return the
    second's count, this call included. One atomic statement, so concurrent calls on every replica
    are all counted; the row is created by the system user (the audit columns of a technical table).
    The caller commits."""
    system_key = select(Consumer.consumer_key).where(Consumer.subject_id == SYSTEM_SUBJECT).scalar_subquery()
    statement = (
        insert(RequestCount)
        .values(
            subject_id=subject,
            window_ts=func.date_trunc("second", func.statement_timestamp()),
            call_cnt=1,
            audit_create_by_consumer_key=system_key,
        )
        .on_conflict_do_update(constraint="ak1_request_cnt", set_={"call_cnt": RequestCount.call_cnt + 1})
        .returning(RequestCount.call_cnt)
    )
    return session.execute(statement).scalar_one()


def delete_before(session: Session, moment: datetime) -> int:
    """Delete the counts of the seconds before `moment`; the number deleted. The caller commits."""
    deleted = session.execute(
        delete(RequestCount).where(RequestCount.window_ts < moment).returning(RequestCount.request_cnt_key)
    ).all()
    return len(deleted)
