"""Schema types of the bill of materials input (contracts/openapi.yaml, BillOfMaterialsInput).

T-01 adds the types that hold the consistency check of the total (BR-11, FR-10), in the
canon's field names, so the invariant vector `bom-total-equals-lines` runs against them;
US-04 adds `BillOfMaterialsInput` and `BomLine` with the other fields on these types.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Self

from pydantic import BaseModel, Field, model_validator
from pydantic_core import PydanticCustomError

from app.core.decimals import DecimalString

TOTAL_NOT_SUM_OF_LINES = "total-not-sum-of-lines"
"""The error code of FR-10 in `errors[].code` and in the vector."""

MONEY_PATTERN = r"^[0-9]+(\.[0-9]{1,2})?$"
"""An amount in the bill's currency, 0 or more, up to two decimals (canon schema Money)."""

Money = Annotated[Decimal, DecimalString(MONEY_PATTERN)]


class BomLineValue(BaseModel):
    """The value of one line of a bill of materials (canon BomLine.lineValue)."""

    line_value: Money = Field(alias="lineValue")


class BomTotal(BaseModel):
    """The lines and the total of a bill of materials (canon BillOfMaterialsInput)."""

    lines: list[BomLineValue] = Field(min_length=1)
    total_value: Money = Field(alias="totalValue")

    @model_validator(mode="after")
    def _total_equals_lines(self) -> Self:
        """The total equals the sum of the line values (BR-11)."""
        if sum((line.line_value for line in self.lines), Decimal(0)) != self.total_value:
            raise PydanticCustomError(TOTAL_NOT_SUM_OF_LINES, "the total is not the sum of the line values")
        return self
