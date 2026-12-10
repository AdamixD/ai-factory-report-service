"""Reading reports and purging expired ones (US-03: FR-03, FR-04, FR-12; US-07: FR-24).

A read computes the report's state from the time (`app.reports.retention`), so the answer holds
whether or not the purge has run. A report of another consumer answers exactly like an unknown
one (404), so no caller learns whether someone else's report exists. Each read logs one entry
with the report ID and the outcome only, never the file or other values (NFR-05).
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus

from sqlalchemy.orm import Session

from app.authz import READ_REPORT, ReportAccess, authorize
from app.core.audit import AuditedSession
from app.core.auth import Principal
from app.core.problems import DomainError
from app.reports import repository
from app.reports.models import Report
from app.reports.retention import State, state

logger = logging.getLogger(__name__)

REPORT_NOT_FOUND = "report-not-found"
"""FR-12, FR-24: the report is unknown, another consumer's or deleted one year after expiry."""
REPORT_EXPIRED = "report-expired"
"""FR-24: the report is past its expiry time; its file is no longer served."""

MEDIA_TYPES = {"pdf": "application/pdf", "csv": "text/csv"}


class ReportNotFound(DomainError):
    def __init__(self) -> None:
        super().__init__(
            REPORT_NOT_FOUND, "No report with this ID is available to the caller.", HTTPStatus.NOT_FOUND
        )


class ReportExpired(DomainError):
    def __init__(self) -> None:
        super().__init__(REPORT_EXPIRED, "The report expired; its file is no longer served.", HTTPStatus.GONE)


@dataclass(frozen=True)
class ReportMetadata:
    """A report's row and its status at the time of the read."""

    report: Report
    status_code: str


@dataclass(frozen=True)
class ReportFileContent:
    """A report's file as it is downloaded: its bytes, media type and file name."""

    content: bytes
    media_type: str
    file_name: str


class ReportService:
    def __init__(self, session: AuditedSession) -> None:
        self.session = session

    def get(self, report_uid: uuid.UUID, principal: Principal) -> ReportMetadata:
        """The report's metadata with its status as of now (FR-04); a read never writes it."""
        now = datetime.now(UTC)
        report = self._readable(report_uid, principal, "report_read", now)
        status = state(report.expiry_ts, now).value
        logger.info("report_read", extra={"report_uid": str(report_uid), "outcome": HTTPStatus.OK.value})
        return ReportMetadata(report=report, status_code=status)

    def file(self, report_uid: uuid.UUID, principal: Principal) -> ReportFileContent:
        """The report's file while it is available (FR-03); 410 once it expired (FR-24)."""
        now = datetime.now(UTC)
        report = self._readable(report_uid, principal, "report_file_read", now)
        content = None
        if state(report.expiry_ts, now) is State.AVAILABLE:
            content = repository.file_content(self.session, report.report_key)
        if content is None:
            logger.info(
                "report_file_read", extra={"report_uid": str(report_uid), "outcome": HTTPStatus.GONE.value}
            )
            raise ReportExpired
        logger.info("report_file_read", extra={"report_uid": str(report_uid), "outcome": HTTPStatus.OK.value})
        return ReportFileContent(
            content=content, media_type=MEDIA_TYPES[report.format_code], file_name=report.file_name
        )

    def _readable(self, report_uid: uuid.UUID, principal: Principal, event: str, now: datetime) -> Report:
        """The caller's report unless it is unknown, another consumer's or deleted (404, FR-12)."""
        owned = repository.find_report(self.session, report_uid)
        if (
            owned is None
            or not authorize(principal, READ_REPORT, ReportAccess(owner_subject=owned.owner_subject))
            or state(owned.report.expiry_ts, now) is State.DELETED
        ):
            logger.info(event, extra={"report_uid": str(report_uid), "outcome": HTTPStatus.NOT_FOUND.value})
            raise ReportNotFound
        return owned.report


def purge(session: Session, now: datetime) -> repository.Purged:
    """Apply retention (BR-08) at `now`: the caller binds the system user and commits."""
    purged = repository.purge(session, now)
    logger.info(
        "reports_purged",
        extra={
            "records_deleted": purged.records,
            "files_deleted": purged.files,
            "reports_expired": purged.expired,
        },
    )
    return purged
