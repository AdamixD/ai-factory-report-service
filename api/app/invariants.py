"""The invariant registry (ai-factory-core FR-29, ADR-0016).

Each vector file `tests/vectors/<invariant>.json` at the product root, by its invariant name,
mapped to the check that runs its cases (`tests/test_invariants.py`). The runner fails on a
vector file without an entry and on an entry without a file. An entry only wraps the domain
type the API itself uses (a schema type with `pydantic_check`, or a function) and translates
its outcome into the vector's error code; the rule itself never lives here. It mirrors the
web's `src/domain/invariants.ts`:

    from pydantic import TypeAdapter

    from app.core.decimals import Percent3
    from app.core.invariants import pydantic_check

    INVARIANTS: dict[str, Check] = {
        "share": pydantic_check(
            TypeAdapter(Percent3),
            {"decimal_string_pattern": "share-format", "decimal_string_type": "share-type"},
        ),
    }
"""

from __future__ import annotations

from app.core.invariants import Check

INVARIANTS: dict[str, Check] = {}
