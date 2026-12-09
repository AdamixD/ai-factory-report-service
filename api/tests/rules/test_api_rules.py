"""GR-API-001 (ADR-0051): a fixed-precision decimal is a string with a pattern in and out."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError

from app.core.decimals import PERCENT3_PATTERN, DecimalString, Percent3

PATTERN = r"^(100(\.0{1,3})?|[0-9]{1,2}(\.[0-9]{1,3})?)$"
Share = Annotated[Decimal, DecimalString(PATTERN)]


class Probe(BaseModel):
    share: Share


@pytest.mark.parametrize("value", ["12.345", "100", "0", "7.5"])
def test_GR_API_001_a_matching_string_is_accepted_and_serialised_as_a_string(value: str) -> None:
    probe = Probe.model_validate({"share": value})
    assert probe.share == Decimal(value)
    assert probe.model_dump(mode="json") == {"share": value}


@pytest.mark.parametrize("value", ["12.3456", "100.5", "-1", "1e2", "abc"])
def test_GR_API_001_a_string_outside_the_pattern_is_refused(value: str) -> None:
    with pytest.raises(ValidationError, match="decimal_string_pattern"):
        Probe.model_validate({"share": value})


@pytest.mark.parametrize("value", [12.345, 12, True])
def test_GR_API_001_a_json_number_is_refused(value: object) -> None:
    with pytest.raises(ValidationError, match="decimal_string_type"):
        Probe.model_validate({"share": value})


def test_GR_API_001_a_decimal_of_the_application_fits_the_pattern() -> None:
    assert Probe(share=Decimal("12.345")).model_dump(mode="json") == {"share": "12.345"}
    with pytest.raises(ValidationError, match="decimal_string_pattern"):
        Probe(share=Decimal("12.3456"))


@pytest.mark.parametrize(
    ("stored", "shown"),
    [("12.345000000000000000", "12.345"), ("100.000000000000000000", "100"), ("0E-18", "0")],
)
def test_GR_API_001_a_decimal_from_a_numeric_38_18_column_loses_its_trailing_zeros(
    stored: str, shown: str
) -> None:
    assert Probe(share=Decimal(stored)).model_dump(mode="json") == {"share": shown}


def test_GR_API_001_the_json_schema_is_the_canons() -> None:
    schema = Probe.model_json_schema()["properties"]["share"]
    schema.pop("title", None)
    assert schema == {"type": "string", "pattern": PATTERN, "format": "decimal"}


class Percent(BaseModel):
    value: Percent3


@pytest.mark.parametrize("value", ["0", "100", "100.000", "12.345", "7.5"])
def test_GR_API_001_percent3_accepts_a_percent_with_three_decimals_and_serialises_a_string(
    value: str,
) -> None:
    percent = Percent.model_validate({"value": value})
    assert percent.value == Decimal(value)
    assert percent.model_dump(mode="json") == {"value": value}


@pytest.mark.parametrize("value", ["100.001", "100.5", "-1", "12.3456", "1e2", "", "12,5"])
def test_GR_API_001_percent3_refuses_a_string_outside_0_to_100_or_three_decimals(value: str) -> None:
    with pytest.raises(ValidationError, match="decimal_string_pattern"):
        Percent.model_validate({"value": value})


@pytest.mark.parametrize("value", [12.5, 12, None])
def test_GR_API_001_percent3_refuses_a_json_number(value: object) -> None:
    with pytest.raises(ValidationError, match="decimal_string_type"):
        Percent.model_validate({"value": value})


def test_GR_API_001_percent3_json_schema_is_the_canons() -> None:
    schema = Percent.model_json_schema()["properties"]["value"]
    schema.pop("title", None)
    assert schema == {"type": "string", "pattern": PERCENT3_PATTERN, "format": "decimal"}
    assert PERCENT3_PATTERN == PATTERN  # the canon of the golden slice and the vitest example


def test_GR_API_001_percent3_from_a_json_number_is_a_422_problem(client: TestClient, app: FastAPI) -> None:
    @app.post("/probe-percent")
    def probe_percent(body: Percent) -> Percent:
        return body

    refused = client.post("/probe-percent", json={"value": 12.5})
    assert refused.status_code == 422
    assert refused.headers["content-type"] == "application/problem+json"
    assert [error["pointer"] for error in refused.json()["errors"]] == ["/value"]
    accepted = client.post("/probe-percent", json={"value": "12.5"})
    assert accepted.status_code == 200
    assert accepted.json() == {"value": "12.5"}
