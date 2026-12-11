"""Reading reports and purging old ones (FR-03, FR-12, FR-23, FR-24, FR-25, FR-27; NFR-02's old counts).

A read computes the report's state from the time (`app.reports.retention`), so the answer holds
whether or not the worker or the purge has recorded a timeout or an expiry. A file is streamed from its
blob in Azure Blob Storage (T-03); an available report whose blob is missing is a server error, logged
`report_file_missing` for operations (T-03 Q3), unless the report expired meanwhile (410). A report of another
consumer answers exactly like an unknown one (404), so no caller learns whether someone else's
report exists. Each read logs one entry with the report ID and the outcome only, never the file,
the input or other values (NFR-11).
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.authz import READ_REPORT, ReportAccess, authorize
from app.core.audit import AuditedSession
from app.core.auth import Principal
from app.core.blob import BlobStore, BlobStoreError, blob_store
from app.core.problems import DomainError
from app.reports import repository
from app.reports.creation import MEDIA_TYPES, log_timeouts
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


class ReportFileMissing(RuntimeError):
    """An available report's blob is missing: a server error (500), never a consumer's mistake (T-03 Q3)."""


@dataclass(frozen=True)
class ReportFileContent:
    """A report's file as it is downloaded: its chunks, size, media type and file name."""

    chunks: Iterator[bytes]
    size: int
    media_type: str
    file_name: str


def _logged(chunks: Iterator[bytes], report_uid: str) -> Iterator[bytes]:
    """The parts of a download; a store that fails after the answer started is logged with the
    report's ID (the connection then breaks: the headers are gone)."""
    try:
        yield from chunks
    except BlobStoreError as exc:
        logger.error(
            "report_file_stream_error", extra={"report_uid": report_uid, "error_type": exc.cause_type}
        )
        raise


class ReportService:
    def __init__(self, session: AuditedSession, store: Annotated[BlobStore, Depends(blob_store)]) -> None:
        self.session = session
        self.store = store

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
        name = (
            repository.file_blob_name(self.session, report.report_key) if current is State.AVAILABLE else None
        )
        chunks = self.store.open(name) if name is not None else None
        if chunks is None and name is not None and read(report, datetime.now(UTC)).state is State.AVAILABLE:
            logger.error("report_file_missing", extra={"report_uid": str(report_uid)})
            raise ReportFileMissing(str(report_uid))
        if chunks is None:  # never rendered into a file, or the purge deleted it (meanwhile)
            logger.info(
                "report_file_read", extra={"report_uid": str(report_uid), "outcome": HTTPStatus.GONE.value}
            )
            raise ReportExpired
        if report.file_size_cnt is None:  # an available report has its size (BR-07): a broken row
            logger.error("report_file_missing", extra={"report_uid": str(report_uid)})
            raise ReportFileMissing(str(report_uid))
        logger.info("report_file_read", extra={"report_uid": str(report_uid), "outcome": HTTPStatus.OK.value})
        return ReportFileContent(
            chunks=_logged(chunks, str(report_uid)),
            size=report.file_size_cnt,
            media_type=MEDIA_TYPES[report.format_code],
            file_name=report.file_name,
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


def purge(session: Session, now: datetime, store: BlobStore | None = None) -> repository.Purged:
    """Record timeouts and apply retention (BR-08, BR-15) at `now`, delete the blobs of the deleted
    files from `store` (default: the process's store; T-03), and delete the request limit's counts
    older than a minute before `now` (ADR-0003): the caller binds the system user and commits. The
    blobs go before the commit, so a store that fails rolls the run back and the next run repeats it;
    an expired report whose blob is already gone answers 410 all the same."""
    purged = repository.purge(session, now)
    store = store or blob_store()
    for name in purged.blob_names:
        store.delete(name)
    counts = request_counts.delete_before(session, now - request_counts.COUNT_RETENTION)
    logger.info(
        "reports_purged",
        extra={
            "records_deleted": purged.records,
            "files_deleted": len(purged.blob_names),
            "reports_expired": purged.expired,
            "reports_timed_out": len(purged.timed_out),
            "request_counts_deleted": counts,
        },
    )
    log_timeouts(purged.timed_out)
    return purged
