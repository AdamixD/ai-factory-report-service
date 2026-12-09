"""Schemas of the recipe card input (contracts/openapi.yaml, RecipeCardInput and its parts).

T-01 added the type that holds the consistency check of the shares (BR-10, FR-09), so the
invariant vector `recipe-card-shares-sum` runs against it; US-02 adds `RecipeCardInput`, whose
`phases` pass the `percent` of every item of every phase through the same rule. The input is
strict (FR-08): an unknown or misnamed field, a decimal as a JSON number or with a comma, and
`q.s.` are refused, each with the field's pointer and a stable code. Nothing of it is stored (BR-09).
US-05 adds the optional details of FR-20 (CR-002): a raw material code per item, the approver's name,
the superseding version and the deviations; each may be omitted or null.
"""

from __future__ import annotations

import datetime
import re
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, WithJsonSchema
from pydantic_core import PydanticCustomError

from app.core.decimals import DecimalString, Percent3

SHARES_NOT_100 = "shares-not-100"
"""The error code of FR-09 in `errors[].code` and in the vector."""


def _sum_to_100(shares: list[Decimal]) -> list[Decimal]:
    """The shares of all ingredients of a recipe card, as received, sum to exactly 100 (BR-10)."""
    total = sum(shares, Decimal(0))
    if total != Decimal(100):
        raise PydanticCustomError(SHARES_NOT_100, "the shares sum to {total}, not 100", {"total": str(total)})
    return shares


IngredientShares = Annotated[list[Percent3], AfterValidator(_sum_to_100)]
"""The `percent` of every item of every phase of a recipe card, in input order."""

BATCH_SIZE_PATTERN = r"^(?!0+(\.0+)?$)[0-9]+(\.[0-9]{1,3})?$"
MASS_PATTERN = r"^(?!0+(\.0+)?$)[0-9]+(\.[0-9]{1,2})?$"
PERCENT4_PATTERN = r"^(100(\.0{1,4})?|[0-9]{1,2}(\.[0-9]{1,4})?)$"

BatchQuantity = Annotated[Decimal, DecimalString(BATCH_SIZE_PATTERN)]
"""A batch size greater than 0 with up to three decimals (canon BatchSize.value)."""
Grams = Annotated[Decimal, DecimalString(MASS_PATTERN)]
"""A mass in grams greater than 0 with up to two decimals (canon PhaseItem.massGrams)."""
Percent4 = Annotated[Decimal, DecimalString(PERCENT4_PATTERN)]
"""A percent from 0 to 100 with up to four decimals (canon Allergen.percentInProduct)."""

ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _json_date(value: object) -> object:
    """Only the JSON form of `format: date` (`2026-10-14`); lax mode would take a number or a date-time."""
    if isinstance(value, datetime.date) and not isinstance(value, datetime.datetime):
        return value
    if isinstance(value, str) and ISO_DATE.fullmatch(value):
        return value
    raise PydanticCustomError("date_type", "Input should be a date as YYYY-MM-DD")


JsonDate = Annotated[datetime.date, BeforeValidator(_json_date)]

STRICT = ConfigDict(extra="forbid", serialize_by_alias=True)
"""Unknown and misnamed fields are refused (`additionalProperties: false`, FR-08)."""


class BatchSize(BaseModel):
    model_config = STRICT

    value: BatchQuantity
    unit: Annotated[Literal["kg"], WithJsonSchema({"type": "string", "enum": ["kg"]})]


class PhaseItem(BaseModel):
    model_config = STRICT

    inci: str = Field(min_length=1, max_length=200)
    trade_name: str = Field(alias="tradeName", min_length=1, max_length=200)
    percent: Percent3
    mass_grams: Grams = Field(alias="massGrams")
    raw_material_code: str | None = Field(default=None, alias="rawMaterialCode", min_length=1, max_length=50)


def _shares_sum_to_100(phases: list[Phase]) -> list[Phase]:
    """BR-10 over every item of every phase, with the rule of `IngredientShares`."""
    _sum_to_100([item.percent for phase in phases for item in phase.items])
    return phases


class Phase(BaseModel):
    model_config = STRICT

    phase: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    items: list[PhaseItem] = Field(min_length=1, max_length=200)


class Allergen(BaseModel):
    model_config = STRICT

    inci: str = Field(min_length=1, max_length=200)
    percent_in_product: Percent4 = Field(alias="percentInProduct")


class Deviation(BaseModel):
    """An approved departure of the formula version from the consumer's own rules, printed as sent (CR-002)."""

    model_config = STRICT

    subject: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=500)


class RecipeCardInput(BaseModel):
    """One version of a formula to render as a recipe card (SRC-03@v1 after grilling)."""

    model_config = STRICT

    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    version: str = Field(min_length=1, max_length=50)
    product_type: Literal["leave_on", "rinse_off"] = Field(alias="productType")
    approved_at: JsonDate = Field(alias="approvedAt")
    batch_size: BatchSize = Field(alias="batchSize")
    phases: Annotated[list[Phase], AfterValidator(_shares_sum_to_100)] = Field(min_length=1, max_length=200)
    allergens: list[Allergen] = Field(max_length=200)
    allergen_heading: str | None = Field(default=None, alias="allergenHeading", min_length=1, max_length=200)
    approver_name: str | None = Field(default=None, alias="approverName", min_length=1, max_length=200)
    superseded_by: str | None = Field(default=None, alias="supersededBy", min_length=1, max_length=50)
    deviations: list[Deviation] | None = Field(default=None, max_length=50)
