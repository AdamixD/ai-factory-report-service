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

ACCEPTED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.ACCEPTED: {
        "description": (
            "The input is valid and the report is accepted in state queued; it is rendered asynchronously."
        ),
        "headers": {
            "Location": {
                "description": "Path of the new report, read with getReport.",
                "schema": {"type": "string"},
            }
        },
    }
}


@router.post(
    "",
    name="createBillOfMaterials",
    summary="Create a bill of materials report in CSV",
    status_code=HTTPStatus.ACCEPTED,
    dependencies=[require_role("BillOfMaterials.Writer")],
    responses={**ACCEPTED, **problem_responses(401, 403, 413, 422), **limited_response()},
    max_body_size=REQUEST_BODY_LIMIT,
)
def create_bill_of_materials(body: BillOfMaterialsInput, service: Service, response: Response) -> Report:
    report = Report.from_row(service.create(body))
    response.headers["Location"] = f"/v1/reports/{report.id}"
    return report
