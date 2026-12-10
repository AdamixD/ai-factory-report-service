"""Accepting a report and recording its rendering, for every report type (FR-21, FR-22, FR-25).

The service of a report type validates the input (the router's schema), names the file and calls
`accept_report`: the report in state queued and its input in one transaction, and one log entry
with the report's metadata only, never the input (BR-09, NFR-11). A worker renders it later
(`app.generation.service`) and records the outcome with `make_available` or `make_failed`, which
delete the input in the same transaction (ADR-0002).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.core.audit import AuditedSession, user_key
from app.core.logging import trace_id_from, trace_id_var
from app.reports import repository
from app.reports.models import Report, ReportFile, ReportInput
from app.reports.retention import RETENTION

logger = logging.getLogger(__name__)

UNSAFE_FILE_CHARACTERS = re.compile(r"[^A-Za-z0-9._-]")


@dataclass(frozen=True)
class Rendered:
    """A rendered report file and its page count (None for a CSV)."""

    content: bytes
    page_cnt: int | None


def safe_file_name(stem: str, extension: str) -> str:
    """`<stem>.<extension>` with every character of `stem` other than A-Z, a-z, 0-9, `.`, `_`, `-` as `_`."""
    return f"{UNSAFE_FILE_CHARACTERS.sub('_', stem)}.{extension}"


def accept_report(
    session: AuditedSession,
    *,
    report_type: str,
    format_code: str,
    template_version: int,
    file_name: str,
    input_json: dict[str, Any],
    accepted_at: datetime,
) -> Report:
    """Store a new queued report of the caller with its input and commit it (FR-21, FR-22)."""
    report = Report(
        consumer_key=user_key(session),
        report_type_code=report_type,
        format_code=format_code,
        template_version_num=str(template_version),
        acceptance_ts=accepted_at,
        report_status_code="queued",
        file_name=file_name,
        input=ReportInput(input_json=input_json, trace_id=trace_id_var.get() or trace_id_from(None)),
    )
    repository.add_report(session, report)
    session.commit()
    logger.info(
        "report_accepted",
        extra={"report_uid": str(report.report_uid), "report_type_code": report_type},
    )
    return report


def make_available(report: Report, rendered: Rendered, generated_at: datetime) -> None:
    """Store the file of a generating report and make it available (BR-07, BR-08); the caller has
    checked its size, deletes its input and commits."""
    report.report_status_code = "available"
    report.generation_ts = generated_at
    report.expiry_ts = generated_at + RETENTION
    report.page_cnt = rendered.page_cnt
    report.file_size_cnt = len(rendered.content)
    report.file = ReportFile(file_bin=rendered.content)


def make_failed(report: Report, error_code: str, failed_at: datetime) -> None:
    """Set a generating report failed (FR-25); the caller deletes its input and commits."""
    report.report_status_code = "failed"
    report.error_code = error_code
    report.failure_ts = failed_at
