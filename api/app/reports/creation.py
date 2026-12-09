"""Storing a newly rendered report, for every report type (FR-01, FR-02, FR-16, BR-13).

The service of a report type renders its file and hands it here: the size check, the report's
row and its file's row in one transaction, and one log entry with the report's metadata only,
never the input or the file (BR-09, NFR-05). A refused file stores nothing (BR-06).
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from http import HTTPStatus

from app.core.audit import AuditedSession, user_key
from app.core.problems import DomainError
from app.limits import REPORT_FILE_LIMIT
from app.reports import repository
from app.reports.models import Report, ReportFile
from app.reports.retention import RETENTION

logger = logging.getLogger(__name__)

FILE_TOO_LARGE = "file-too-large"
"""BR-13: the rendered file is over 10 MB."""
UNSAFE_FILE_CHARACTERS = re.compile(r"[^A-Za-z0-9._-]")


def safe_file_name(stem: str, extension: str) -> str:
    """`<stem>.<extension>` with every character of `stem` other than A-Z, a-z, 0-9, `.`, `_`, `-` as `_`."""
    return f"{UNSAFE_FILE_CHARACTERS.sub('_', stem)}.{extension}"


def create_report(
    session: AuditedSession,
    *,
    report_type: str,
    format_code: str,
    template_version: int,
    content: bytes,
    page_cnt: int | None,
    file_name: str,
    generated_at: datetime,
    render_ms: int,
) -> Report:
    """Store `content` as a new available report of the caller and commit it."""
    size = len(content)
    if size > REPORT_FILE_LIMIT:
        logger.info("report_file_too_large", extra={"file_size_cnt": size, "page_cnt": page_cnt})
        raise DomainError(
            FILE_TOO_LARGE,
            f"The rendered file has {size} bytes; a report file is at most {REPORT_FILE_LIMIT} bytes.",
            HTTPStatus.UNPROCESSABLE_CONTENT,
        )
    report = Report(
        consumer_key=user_key(session),
        report_type_code=report_type,
        format_code=format_code,
        template_version_num=str(template_version),
        report_status_code="available",
        generation_ts=generated_at,
        expiry_ts=generated_at + RETENTION,
        page_cnt=page_cnt,
        file_name=file_name,
        file_size_cnt=size,
        file=ReportFile(file_bin=content),
    )
    repository.add_report(session, report)
    session.commit()
    logger.info(
        "report_created",
        extra={
            "report_uid": str(report.report_uid),
            "report_type_code": report_type,
            "page_cnt": page_cnt,
            "file_size_cnt": size,
            "render_ms": render_ms,
        },
    )
    return report
