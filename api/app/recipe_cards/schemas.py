"""Schema types of the recipe card input (contracts/openapi.yaml, RecipeCardInput).

T-01 adds the type that holds the consistency check of the shares (BR-10, FR-09), so the
invariant vector `recipe-card-shares-sum` runs against it; US-02 adds `RecipeCardInput`, whose
validation passes the `percent` of every item of every phase through `IngredientShares`.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator
from pydantic_core import PydanticCustomError

from app.core.decimals import Percent3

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
