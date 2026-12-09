"""The request field types refuse what the canon refuses (core T-29, #326).

Managed by ai-factory-core (stack package `fastapi`): do not edit.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from app.core.jsontypes import JsonBool, JsonInt, Moment, Uuid

UTC = datetime.UTC
ID = "6f1c2d3e-4b5a-4c7d-8e9f-0a1b2c3d4e5f"


@pytest.mark.parametrize(
    ("kind", "accepted", "refused"),
    [
        (
            Moment,
            [
                "2026-12-08T10:00:00Z",
                "2026-12-08t10:00:00.5+01:00",
                datetime.datetime(2026, 1, 1, tzinfo=UTC),
            ],
            [1765188000, 1765188000.0, "2026-12-08T10:00:00", "2026-12-08", "yesterday", None],
        ),
        (Uuid, [ID, ID.upper(), uuid.UUID(ID)], [ID.replace("-", ""), "{" + ID + "}", 12, None]),
        (JsonInt, [1, 1.0, -3, 0], ["1", True, False, 1.5, None]),
        (JsonBool, [True, False], ["true", 1, 0, "false", None]),
    ],
)
def test_only_the_json_forms_of_the_canon_are_accepted(
    kind: Any, accepted: list[object], refused: list[object]
) -> None:
    adapter: TypeAdapter[object] = TypeAdapter(kind)
    for value in accepted:
        adapter.validate_python(value)
    for value in refused:
        with pytest.raises(ValidationError):
            adapter.validate_python(value)


def test_the_values_are_the_base_types() -> None:
    assert TypeAdapter(JsonInt).validate_python(2.0) == 2
    assert type(TypeAdapter(JsonInt).validate_python(2.0)) is int
    assert TypeAdapter(Uuid).validate_python(ID.upper()) == uuid.UUID(ID)
    moment = TypeAdapter(Moment).validate_python("2026-12-08T10:00:00+01:00")
    assert moment.utcoffset() == datetime.timedelta(hours=1)


class Order(BaseModel):
    due_ts: Moment = Field(alias="dueTs")
    category_id: Uuid = Field(alias="categoryId")
    copies: JsonInt = Field(ge=1, le=10)
    urgent: JsonBool


def test_the_schema_is_the_canons_with_the_fields_constraints() -> None:
    properties = Order.model_json_schema()["properties"]
    assert properties["dueTs"] == {"type": "string", "format": "date-time", "title": "Duets"}
    assert properties["categoryId"] == {"type": "string", "format": "uuid", "title": "Categoryid"}
    assert properties["copies"] == {"type": "integer", "minimum": 1, "maximum": 10, "title": "Copies"}
    assert properties["urgent"] == {"type": "boolean", "title": "Urgent"}


def test_a_lax_body_is_a_422_through_fastapi() -> None:
    app = FastAPI()

    @app.post("/orders")
    def create(body: Order) -> dict[str, int]:
        return {"copies": body.copies}

    client = TestClient(app)
    body = {"dueTs": "2026-12-08T10:00:00Z", "categoryId": ID, "copies": 2.0, "urgent": False}
    assert client.post("/orders", json=body).json() == {"copies": 2}
    for field, lax in (
        ("dueTs", 1765188000),
        ("categoryId", ID.replace("-", "")),
        ("copies", "2"),
        ("urgent", 1),
    ):
        assert client.post("/orders", json={**body, field: lax}).status_code == 422, field
    assert client.post("/orders", json={**body, "copies": 0}).status_code == 422
