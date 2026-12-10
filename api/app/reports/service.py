"""Reading reports and purging old ones (FR-03, FR-12, FR-23, FR-24, FR-25, FR-27; NFR-02's old counts).

A read computes the report's state from the time (`app.reports.retention`), so the answer holds
whether or not the worker or the purge has recorded a timeout or an expiry. A report of another
consumer answers exactly like an unknown one (404), so no caller learns whether someone else's
report exists. Each read logs one entry with the report ID and the outcome only, never the file,
the input or other values (NFR-11).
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
from app.reports.creation import log_timeouts
from app.reports.models import Report
from app.reports.retention import Reading, State, read
from app.request_limit import repository as request_counts

logger = logging.getLogger(__name__)

REPORT_NOT_FOUND = "report-not-found"
"""FR-12, FR-24: the report is unknown, another consumer's or deleted one year after expiry."""
REPORT_EXPIRED = "report-expired"
"""FR-24: the report is past its expiry time; its file is no longer served."""
REPORT_NOT_READY = "report-not-ready"
"""FR-27: the report is queued or generating; its file does not exist yet."""
REPORT_FAILED = "report-failed"
"""FR-27: the report failed; it has no file (its error code says why)."""
RETRY_AFTER_SECONDS = "2"
"""US-06 Q4: how long a consumer waits before asking again for a file that is not ready."""

MEDIA_TYPES = {"pdf": "application/pdf", "csv": "text/csv"}


class ReportNotFound(DomainError):
    def __init__(self) -> None:
        super().__init__(
            REPORT_NOT_FOUND, "No report with this ID is available to the caller.", HTTPStatus.NOT_FOUND
        )


class ReportExpired(DomainError):
    def __init__(self) -> None:
        super().__init__(REPORT_EXPIRED, "The report expired; its file is no longer served.", HTTPStatus.GONE)


class ReportNotReady(DomainError):
    def __init__(self) -> None:
        self.headers = {"Retry-After": RETRY_AFTER_SECONDS}
        super().__init__(
            REPORT_NOT_READY, "The report is not rendered yet; ask again later.", HTTPStatus.CONFLICT
        )


class ReportFailed(DomainError):
    def __init__(self) -> None:
        super().__init__(
            REPORT_FAILED,
            "The report failed and has no file; read the report for its error code.",
            HTTPStatus.CONFLICT,
        )


@dataclass(frozen=True)
class ReportMetadata:
    """A report's row and its state and error code at the time of the read."""

    report: Report
    reading: Reading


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
        """The report's metadata with its state as of now (FR-23); a read never writes it."""
        now = datetime.now(UTC)
        report = self._readable(report_uid, principal, "report_read", now)
        reading = read(report, now)
        logger.info("report_read", extra={"report_uid": str(report_uid), "outcome": HTTPStatus.OK.value})
        return ReportMetadata(report=report, reading=reading)

    def file(self, report_uid: uuid.UUID, principal: Principal) -> ReportFileContent:
        """The report's file while it is available (FR-03); 409 before (FR-27), 410 once it expired (FR-24)."""
        now = datetime.now(UTC)
        report = self._readable(report_uid, principal, "report_file_read", now)
        current = read(report, now).state
        if current in (State.QUEUED, State.GENERATING, State.FAILED):
            logger.info(
                "report_file_read",
                extra={
                    "report_uid": str(report_uid),
                    "outcome": HTTPStatus.CONFLICT.value,
                    "state": current.value,
                },
            )
            raise ReportFailed if current is State.FAILED else ReportNotReady
        content = None
        if current is State.AVAILABLE:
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
        """The caller's report unless it is unknown, another consumer's or deleted (404, FR-12, FR-24)."""
        owned = repository.find_report(self.session, report_uid)
        if (
            owned is None
            or not authorize(principal, READ_REPORT, ReportAccess(owner_subject=owned.owner_subject))
            or read(owned.report, now).state is State.DELETED
        ):
            logger.info(event, extra={"report_uid": str(report_uid), "outcome": HTTPStatus.NOT_FOUND.value})
            raise ReportNotFound
        return owned.report


def purge(session: Session, now: datetime) -> repository.Purged:
    """Record timeouts and apply retention (BR-08, BR-15) at `now`, and delete the request limit's
    counts older than a minute before `now` (ADR-0003): the caller binds the system user and commits."""
    purged = repository.purge(session, now)
    counts = request_counts.delete_before(session, now - request_counts.COUNT_RETENTION)
    logger.info(
        "reports_purged",
        extra={
            "records_deleted": purged.records,
            "files_deleted": purged.files,
            "reports_expired": purged.expired,
            "reports_timed_out": len(purged.timed_out),
            "request_counts_deleted": counts,
        },
    )
    log_timeouts(purged.timed_out)
    return purged
