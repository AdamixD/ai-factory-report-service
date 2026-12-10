"""Queries of the request limit's counts (NFR-02, ADR-0003): the only module that touches `request_cnt`."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.audit import system_session, user_key
from app.request_limit.models import RequestCount

COUNT_RETENTION = timedelta(minutes=1)
"""How long a second's count is kept: the purge deletes the older ones (ADR-0003)."""


def system_user_key(session: Session) -> int:
    """The system user's key, resolved by `app.core.audit` on the connection of `session` without
    binding `session` itself to the system user (the request's operation writes as its caller)."""
    with Session(bind=session.connection()) as own:
        return user_key(system_session(own))


def count_call(session: Session, subject: str, creator: int) -> int:
    """Count one call of `subject` in the current second of the database clock and return the
    second's count, this call included. One atomic statement, so concurrent calls on every replica
    are all counted; a new row is created by `creator`, the system user (`system_user_key`; the audit
    columns of a technical table). The caller commits."""
    statement = (
        insert(RequestCount)
        .values(
            subject_id=subject,
            window_ts=func.date_trunc("second", func.statement_timestamp()),
            call_cnt=1,
            audit_create_by_consumer_key=creator,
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
