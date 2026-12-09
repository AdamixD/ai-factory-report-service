"""Schema types of the bill of materials input (contracts/openapi.yaml, BillOfMaterialsInput).

US-04 adds the request and response schemas; T-01 adds the consistency check of the total
(BR-11, FR-10), so the invariant vector `bom-total-equals-lines` runs against the type the
endpoint will use.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from app.core.decimals import DecimalString

MONEY_PATTERN = r"^[0-9]{1,12}(\.[0-9]{1,2})?$"
"""An amount in the bill's currency, 0 or more, up to two decimals (canon schema Money)."""

Money = Annotated[Decimal, DecimalString(MONEY_PATTERN)]


class BomTotals(BaseModel):
    """The line values and the total of a bill of materials, as received."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    line_values: list[Money] = Field(alias="lineValues", min_length=1)
    total_value: Money = Field(alias="totalValue")

    @model_validator(mode="after")
    def _total_equals_lines(self) -> Self:
        """The total equals the sum of the line values (BR-11)."""
        if sum(self.line_values, Decimal(0)) != self.total_value:
            raise PydanticCustomError(
                "total_not_sum_of_lines",
                "the total is not the sum of the line values",
                {"code": "total-not-sum-of-lines"},
            )
        return self
