"""GET /v1/reports/{reportId} and its file (getReport, downloadReportFile of contracts/openapi.yaml)."""

from __future__ import annotations

import uuid
from http import HTTPStatus
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Response
from fastapi.responses import StreamingResponse

from app.core.auth import Principal, current_principal, require_role
from app.core.problems import problem_responses
from app.core.rate_limit import limited_response
from app.reports.schemas import Report
from app.reports.service import ReportService

router = APIRouter(prefix="/reports", tags=["Reports"])

Service = Annotated[ReportService, Depends()]
Caller = Annotated[Principal, Depends(current_principal)]
ReportId = Annotated[
    uuid.UUID, Path(alias="reportId", description="Identifier of the report (report.report_uid).")
]

NO_STORE = "no-store"
"""The file and the metadata are business secrets: no cache keeps them (spec Q2)."""

CACHE_CONTROL: dict[str, Any] = {
    "Cache-Control": {"description": "no-store - no cache keeps the answer.", "schema": {"type": "string"}}
}
NOT_AVAILABLE = problem_responses(HTTPStatus.CONFLICT)
"""409 of downloadReportFile (the canon's NotAvailable): Retry-After only with report-not-ready (FR-27)."""
NOT_AVAILABLE[HTTPStatus.CONFLICT]["headers"] = {
    "Retry-After": {
        "description": "Seconds to wait before asking again; only with code report-not-ready.",
        "schema": {"type": "integer", "minimum": 1},
    }
}
FILE: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "The report's file in the format of its report type.",
        "headers": {
            "Content-Disposition": {
                "description": "attachment, with the report's file name.",
                "schema": {"type": "string"},
            },
            **CACHE_CONTROL,
        },
        "content": {
            "application/pdf": {"schema": {"type": "string", "contentMediaType": "application/pdf"}},
            "text/csv": {"schema": {"type": "string", "contentMediaType": "text/csv"}},
        },
    }
}


@router.get(
    "/{reportId}",
    name="getReport",
    summary="Read a report's metadata",
    dependencies=[require_role("Report.Reader")],
    responses={
        200: {"description": "The report's metadata.", "headers": CACHE_CONTROL},
        **problem_responses(401, 403, 404, 422),
        **limited_response(),
    },
)
def get_report(report_id: ReportId, service: Service, principal: Caller, response: Response) -> Report:
    found = service.get(report_id, principal)
    response.headers["Cache-Control"] = NO_STORE
    return Report.from_row(found.report, found.reading)


@router.get(
    "/{reportId}/file",
    name="downloadReportFile",
    summary="Download a report's file",
    dependencies=[require_role("Report.Reader")],
    response_class=Response,
    responses={**FILE, **problem_responses(401, 403, 404, 410, 422), **NOT_AVAILABLE, **limited_response()},
)
def download_report_file(report_id: ReportId, service: Service, principal: Caller) -> Response:
    file = service.file(report_id, principal)
    return StreamingResponse(  # from its blob, one part at a time (T-03)
        file.chunks,
        media_type=file.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{file.file_name}"',
            "Cache-Control": NO_STORE,
            "Content-Length": str(file.size),
        },
    )
