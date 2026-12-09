"""The invariant registry (ai-factory-core FR-29, ADR-0016).

Each vector file `tests/vectors/<invariant>.json` at the product root, by its invariant name,
mapped to the check that runs its cases (`tests/test_invariants.py`). The runner fails on a
vector file without an entry and on an entry without a file. An entry only wraps the domain
type the API itself uses (a schema type with `pydantic_check`) and translates its outcome into
the vector's error code; the rule itself never lives here.
"""

from __future__ import annotations

from pydantic import TypeAdapter

from app.bills_of_materials.schemas import TOTAL_NOT_SUM_OF_LINES, BomTotal
from app.core.invariants import Check, pydantic_check
from app.recipe_cards.schemas import SHARES_NOT_100, IngredientShares

INVARIANTS: dict[str, Check] = {
    "recipe-card-shares-sum": pydantic_check(TypeAdapter(IngredientShares), {SHARES_NOT_100: SHARES_NOT_100}),
    "bom-total-equals-lines": pydantic_check(
        TypeAdapter(BomTotal), {TOTAL_NOT_SUM_OF_LINES: TOTAL_NOT_SUM_OF_LINES}
    ),
}
