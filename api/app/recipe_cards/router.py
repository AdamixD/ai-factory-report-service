"""POST /v1/recipe-cards (createRecipeCard of contracts/openapi.yaml): validate, create, map."""

from __future__ import annotations

from http import HTTPStatus
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response

from app.core.auth import require_role
from app.core.problems import problem_responses
from app.core.rate_limit import limited_response
from app.limits import REQUEST_BODY_LIMIT
from app.recipe_cards.schemas import RecipeCardInput
from app.recipe_cards.service import RecipeCardService
from app.reports.schemas import Report

router = APIRouter(prefix="/recipe-cards", tags=["Recipe cards"])

Service = Annotated[RecipeCardService, Depends()]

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
    name="createRecipeCard",
    summary="Create a recipe card report in PDF",
    status_code=HTTPStatus.ACCEPTED,
    dependencies=[require_role("RecipeCard.Writer")],
    responses={**ACCEPTED, **problem_responses(401, 403, 413, 422), **limited_response()},
    max_body_size=REQUEST_BODY_LIMIT,
)
def create_recipe_card(body: RecipeCardInput, service: Service, response: Response) -> Report:
    report = Report.from_row(service.create(body))
    response.headers["Location"] = f"/v1/reports/{report.id}"
    return report
