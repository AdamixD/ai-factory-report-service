# Review record: 038-bom-csv

## Round 1 – 2026-12-09 – `b182be0`

Axes: spec, standards, contract

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R1-1 | P2 | spec | api/tests/test_bills_of_materials.py | spec Edge Cases | No test sends a whitespace-only text or one with a leading space, so trimming the consumer's text could be added without a failing test. | fixed in `686bf64` |
| R1-2 | P3 | spec | api/app/bills_of_materials/schemas.py:77 | plan Decisions 1 | The inherited `lines` and `totalValue` come before `configurationId`, `configurationName` and `currency`, not in the canon's order the plan names; it shows in the exported schema and in the order of several errors. | fixed in `686bf64` |
| R1-3 | P3 | standards | api/app/rendering/pdf.py:30 | – | `__all__` re-exports `TEMPLATES`, `TemplateNotFound` and `current_version` only for api/tests/test_recipe_cards.py:90-92; pointing the test at `app.rendering.versions` removes the shim. | fixed in `686bf64` |
| R1-4 | P3 | standards | api/app/bills_of_materials/service.py:30 | – | `UNSAFE_FILE_CHARACTERS` repeats api/app/recipe_cards/service.py:28; the file-name rule could live in one place. | fixed in `686bf64` |
| R1-5 | P3 | standards | api/tests/test_bills_of_materials_api.py:117 | III | Test comments cite the spec-local IDs FR-013, FR-006, FR-007, FR-008, FR-009 and SC-003 (also api/tests/test_bills_of_materials.py:136, :195), which read like the product's FR-13 or FR-07. | fixed in `686bf64` |

Verdict: pass with remarks

## Round 2 – 2026-12-09 – `686bf64`

Axes: spec, standards

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|

Verdict: pass
