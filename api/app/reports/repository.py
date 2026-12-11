"""Queries of the report tables: the only module of the domain that touches the database."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session, raiseload

from app.reports.models import Consumer, Report, ReportFile, ReportInput
from app.reports.retention import GENERATION_BOUND, GENERATION_TIMEOUT, PENDING, RECORD_RETENTION, deadline


@dataclass(frozen=True)
class Owned:
    """A report with the token subject of the consumer that created it."""

    report: Report
    owner_subject: str


def add_report(session: Session, report: Report) -> Report:
    """Insert `report` with its file or its input; the caller's transaction commits them."""
    session.add(report)
    session.flush()
    return report


def find_report(session: Session, report_uid: uuid.UUID) -> Owned | None:
    """The report with this public ID and its owner's subject, without its file; None if unknown."""
    row = session.execute(
        select(Report, Consumer.subject_id)
        .join(Consumer, Consumer.consumer_key == Report.consumer_key)
        .where(Report.report_uid == report_uid)
        .options(raiseload(Report.file), raiseload(Report.input))
    ).one_or_none()
    return None if row is None else Owned(report=row[0], owner_subject=row[1])


def file_blob_name(session: Session, report_key: int) -> str | None:
    """The name of the blob that holds a report's file (T-03); None when the purge deleted it."""
    return session.scalar(select(ReportFile.blob_name).where(ReportFile.report_key == report_key))


@dataclass(frozen=True)
class Claimed:
    """A report a worker took to render: what rendering needs, copied out of its transaction."""

    report_key: int
    report_uid: uuid.UUID
    report_type_code: str
    format_code: str
    template_version_num: str
    acceptance_ts: datetime
    owner_subject: str
    input_json: dict[str, Any]
    trace_id: str


def claim_next(session: Session, now: datetime) -> Claimed | None:
    """Take the oldest queued report still within its bound and set it generating (ADR-0002).

    `SKIP LOCKED` lets concurrent workers take different reports; the caller commits.
    """
    report = session.scalars(
        select(Report)
        .where(Report.report_status_code == "queued", Report.acceptance_ts > now - GENERATION_BOUND)
        .order_by(Report.acceptance_ts, Report.report_key)
        .limit(1)
        .with_for_update(skip_locked=True)
        .options(raiseload(Report.file))
    ).first()
    if report is None:
        return None
    stored = session.get(ReportInput, report.report_key)
    owner = session.scalar(select(Consumer.subject_id).where(Consumer.consumer_key == report.consumer_key))
    assert stored is not None
    assert owner is not None
    report.report_status_code = "generating"
    session.flush()
    return Claimed(
        report_key=report.report_key,
        report_uid=report.report_uid,
        report_type_code=report.report_type_code,
        format_code=report.format_code,
        template_version_num=report.template_version_num,
        acceptance_ts=report.acceptance_ts,
        owner_subject=owner,
        input_json=stored.input_json,
        trace_id=stored.trace_id,
    )


def lock_generating(session: Session, report_key: int) -> Report | None:
    """The report still generating, locked until the caller commits; None if it left that state."""
    return session.scalars(
        select(Report)
        .where(Report.report_key == report_key, Report.report_status_code == "generating")
        .with_for_update()
    ).first()


def delete_input(session: Session, report_keys: list[int]) -> None:
    """Delete the inputs of these reports (NFR-11); the caller's transaction commits."""
    if report_keys:
        session.execute(delete(ReportInput).where(ReportInput.report_key.in_(report_keys)))


@dataclass(frozen=True)
class TimedOut:
    """A report recorded failed with a timeout: what its end entry in the log needs (NFR-13)."""

    report_uid: uuid.UUID
    report_type_code: str
    owner_subject: str
    trace_id: str | None
    was_queued: bool


def record_timeouts(session: Session, now: datetime) -> list[TimedOut]:
    """Set every report still queued or generating past its bound failed with a timeout and delete
    its input (FR-25, BR-15). A report a worker is finishing is locked and skipped: the worker
    records the timeout itself. The caller commits and logs each report's end."""
    rows = session.execute(
        select(Report, Consumer.subject_id, ReportInput.trace_id)
        .join(Consumer, Consumer.consumer_key == Report.consumer_key)
        .outerjoin(ReportInput, ReportInput.report_key == Report.report_key)
        .where(Report.report_status_code.in_(PENDING), Report.acceptance_ts <= now - GENERATION_BOUND)
        .with_for_update(of=Report, skip_locked=True)
        .options(raiseload(Report.file), raiseload(Report.input))
    ).all()
    timed_out = []
    for report, owner, trace_id in rows:
        timed_out.append(
            TimedOut(
                report_uid=report.report_uid,
                report_type_code=report.report_type_code,
                owner_subject=owner,
                trace_id=trace_id,
                was_queued=report.report_status_code == "queued",
            )
        )
        # Through the unit of work, so the audit columns record the change (app.core.audit).
        report.report_status_code = "failed"
        report.error_code = GENERATION_TIMEOUT
        report.failure_ts = deadline(report.acceptance_ts)
    session.flush()
    delete_input(session, [report.report_key for report, _, _ in rows])
    return timed_out


@dataclass(frozen=True)
class Purged:
    """What one purge changed: deleted records, the blobs of the deleted files, reports marked expired
    or timed out."""

    records: int
    blob_names: list[str]
    expired: int
    timed_out: list[TimedOut]


def purge(session: Session, now: datetime) -> Purged:
    """Record timeouts, delete records one year past expiry or failure, then the files of expired
    reports, then mark them expired (BR-08, BR-15); the caller deletes the returned blobs and commits.
    A second run at the same time changes nothing."""
    timed_out = record_timeouts(session, now)
    past_retention = or_(
        Report.expiry_ts <= now - RECORD_RETENTION, Report.failure_ts <= now - RECORD_RETENTION
    )
    # Every file of an expired report, those of records deleted below with them (only an available
    # report has a file, and one past its record's retention is past its expiry).
    blob_names = list(
        session.scalars(
            select(ReportFile.blob_name)
            .join(Report, Report.report_key == ReportFile.report_key)
            .where(Report.expiry_ts <= now)
        )
    )
    records = session.execute(delete(Report).where(past_retention).returning(Report.report_key)).all()
    expired_keys = select(Report.report_key).where(Report.expiry_ts <= now)
    session.execute(delete(ReportFile).where(ReportFile.report_key.in_(expired_keys)))
    marked = session.scalars(
        select(Report)
        .where(Report.expiry_ts <= now, Report.report_status_code != "expired")
        .options(raiseload(Report.file), raiseload(Report.input))
    ).all()
    for report in marked:
        report.report_status_code = "expired"
    session.flush()
    return Purged(records=len(records), blob_names=blob_names, expired=len(marked), timed_out=timed_out)
