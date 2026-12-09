"""POST /v1/bills-of-materials (createBillOfMaterials of contracts/openapi.yaml): validate, create, map."""

from __future__ import annotations

from http import HTTPStatus
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response

from app.bills_of_materials.schemas import BillOfMaterialsInput
from app.bills_of_materials.service import BillOfMaterialsService
from app.core.auth import require_role
from app.core.problems import problem_responses
from app.core.rate_limit import limited_response
from app.limits import REQUEST_BODY_LIMIT
from app.reports.schemas import Report

router = APIRouter(prefix="/bills-of-materials", tags=["Bills of materials"])

Service = Annotated[BillOfMaterialsService, Depends()]

CREATED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.CREATED: {
        "description": "The report was generated; its file is downloaded with downloadReportFile.",
        "headers": {"Location": {"description": "Path of the new report.", "schema": {"type": "string"}}},
    }
}


@router.post(
    "",
    name="createBillOfMaterials",
    summary="Create a bill of materials report in CSV",
    status_code=HTTPStatus.CREATED,
    dependencies=[require_role("BillOfMaterials.Writer")],
    responses={**CREATED, **problem_responses(401, 403, 413, 422), **limited_response()},
    max_body_size=REQUEST_BODY_LIMIT,
)
def create_bill_of_materials(body: BillOfMaterialsInput, service: Service, response: Response) -> Report:
    report = Report.from_row(service.create(body))
    response.headers["Location"] = f"/v1/reports/{report.id}"
    return report
