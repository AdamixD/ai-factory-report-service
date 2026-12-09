"""Queries of the report tables: the only module of the domain that touches the database."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, raiseload

from app.reports.models import Consumer, Report, ReportFile
from app.reports.retention import RECORD_RETENTION


@dataclass(frozen=True)
class Owned:
    """A report with the token subject of the consumer that created it."""

    report: Report
    owner_subject: str


def add_report(session: Session, report: Report) -> Report:
    """Insert `report` with its file (one row each); the caller's transaction commits them."""
    session.add(report)
    session.flush()
    return report


def find_report(session: Session, report_uid: uuid.UUID) -> Owned | None:
    """The report with this public ID and its owner's subject, without its file; None if unknown."""
    row = session.execute(
        select(Report, Consumer.subject_id)
        .join(Consumer, Consumer.consumer_key == Report.consumer_key)
        .where(Report.report_uid == report_uid)
        .options(raiseload(Report.file))
    ).one_or_none()
    return None if row is None else Owned(report=row[0], owner_subject=row[1])


def file_content(session: Session, report_key: int) -> bytes | None:
    """The bytes of a report's file; None when the purge deleted it."""
    return session.scalar(select(ReportFile.file_bin).where(ReportFile.report_key == report_key))


@dataclass(frozen=True)
class Purged:
    """What one purge changed: deleted records, deleted files, reports marked expired."""

    records: int
    files: int
    expired: int


def purge(session: Session, now: datetime) -> Purged:
    """Delete records one year past expiry, then the files of expired reports, then mark them
    expired (BR-08); the caller's transaction commits. A second run at the same time changes nothing."""
    records = session.execute(
        delete(Report).where(Report.expiry_ts <= now - RECORD_RETENTION).returning(Report.report_key)
    ).all()
    expired_keys = select(Report.report_key).where(Report.expiry_ts <= now)
    files = session.execute(
        delete(ReportFile).where(ReportFile.report_key.in_(expired_keys)).returning(ReportFile.report_key)
    ).all()
    # Through the unit of work, so the audit columns record the change (app.core.audit).
    marked = session.scalars(
        select(Report)
        .where(Report.expiry_ts <= now, Report.report_status_code != "expired")
        .options(raiseload(Report.file))
    ).all()
    for report in marked:
        report.report_status_code = "expired"
    session.flush()
    return Purged(records=len(records), files=len(files), expired=len(marked))
