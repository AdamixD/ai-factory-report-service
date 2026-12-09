"""Schemas of the bill of materials input (contracts/openapi.yaml, BillOfMaterialsInput and BomLine).

T-01 added the types that hold the consistency check of the total (BR-11, FR-10), in the canon's
field names, so the invariant vector `bom-total-equals-lines` runs against them; US-04 adds
`BillOfMaterialsInput` and `BomLine`, whose total has the same rule, so the endpoint and the
vector share one rule.
The input is strict (FR-08): an unknown or misnamed field, an amount as a JSON number or with more
than two decimals, a quantity that is not a JSON integer and a component type outside the closed
list are refused, each with the field's pointer and a stable code. The service checks no other
consistency: a line's value is blade-maker's calculation (BR-12, PO 2026-12-09). Nothing of the
input is stored (BR-09).
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator
from pydantic_core import PydanticCustomError

from app.core.decimals import DecimalString
from app.core.jsontypes import JsonInt

TOTAL_NOT_SUM_OF_LINES = "total-not-sum-of-lines"
"""The error code of FR-10 in `errors[].code` and in the vector."""

MONEY_PATTERN = r"^[0-9]+(\.[0-9]{1,2})?$"
"""An amount in the bill's currency, 0 or more, up to two decimals (canon schema Money)."""

type Money = Annotated[Decimal, DecimalString(MONEY_PATTERN)]
"""A type alias, so the API description names it as the canon does (components.schemas.Money)."""

STRICT = ConfigDict(extra="forbid", serialize_by_alias=True)
"""Unknown and misnamed fields are refused (`additionalProperties: false`, FR-08)."""


class HasLineValue(Protocol):
    @property
    def line_value(self) -> Decimal: ...


def _total_equals_lines(total: Decimal, info: ValidationInfo) -> Decimal:
    """The total equals the sum of the line values, as received (BR-11).

    The one rule of `BomTotal` (the vector's type) and `BillOfMaterialsInput` (the endpoint's).
    It runs after `lines` and only when they are valid; its error points at `totalValue`.
    """
    lines: Sequence[HasLineValue] | None = info.data.get("lines")
    if lines is not None and sum((line.line_value for line in lines), Decimal(0)) != total:
        raise PydanticCustomError(TOTAL_NOT_SUM_OF_LINES, "the total is not the sum of the line values")
    return total


class BomLineValue(BaseModel):
    """The value of one line of a bill of materials (canon BomLine.lineValue)."""

    line_value: Money = Field(alias="lineValue")


class BomTotal(BaseModel):
    """The lines and the total of a bill of materials (canon BillOfMaterialsInput)."""

    lines: list[BomLineValue] = Field(min_length=1)
    total_value: Money = Field(alias="totalValue")

    _total = field_validator("total_value")(_total_equals_lines)


class BomLine(BaseModel):
    """One part of the configuration (canon BomLine), its fields in the canon's order."""

    model_config = STRICT

    part_no: str = Field(alias="partNo", min_length=1, max_length=50)
    description: str = Field(min_length=1, max_length=200)
    component_type: Literal["handle", "head", "blade_set", "cartridge", "guard"] = Field(
        alias="componentType"
    )
    qty: JsonInt = Field(ge=1)
    unit_cost: Money = Field(alias="unitCost")
    line_value: Money = Field(alias="lineValue")


class BillOfMaterialsInput(BaseModel):
    """One razor configuration to render as a bill of materials (SRC-04@v1 after grilling).

    Its fields are in the canon's order; its total has the rule of `BomTotal` (BR-11).
    """

    model_config = STRICT

    configuration_id: str = Field(alias="configurationId", min_length=1, max_length=50)
    configuration_name: str = Field(alias="configurationName", min_length=1, max_length=200)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    lines: list[BomLine] = Field(min_length=1, max_length=200)
    total_value: Money = Field(alias="totalValue")

    _total = field_validator("total_value")(_total_equals_lines)
