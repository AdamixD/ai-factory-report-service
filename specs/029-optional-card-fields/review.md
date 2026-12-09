# Review record: 029-optional-card-fields

## Round 1 – 2026-12-09 – `14e3433`

Axes: spec, standards, contract, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R1-1 | P1 | spec | api/tests/test_recipe_cards.py:203 | AC US3/2 | No test sends `rawMaterialCode: null` on an item; null on the per-item field, accepted and laid out without "Kod surowca", is never checked. | open |
| R1-2 | P2 | spec | api/tests/test_recipe_cards.py:275 | AC US4/1 | An empty deviation `description` (US4/1) and a number in place of a deviation's `description` (US4/4) have no test. | open |
| R1-3 | P2 | standards | api/tests/test_recipe_cards.py:229 | tasks.md T011 | `test_texts_at_their_limits_print_in_full` never asserts that the 200-character approver name or a 500-character description appears in full. | open |
| R1-4 | P3 | spec | api/tests/test_recipe_cards.py:245 | tasks.md T011 | The escaping test puts markup into a deviation but asserts it only on the approver line. | open |
| R1-5 | P3 | spec | api/tests/test_recipe_cards.py:163 | AC US2/1 | The banner's place "under the title" is not asserted, only its text. | open |
| R1-6 | P3 | standards | api/tests/test_recipe_cards.py:219 | – | `test_an_empty_list_of_deviations_prints_no_section` checks only `context()` and also asserts `has_codes`, unrelated to its name. | open |
| R1-7 | P3 | standards | api/app/templates/recipe_card/v2/card.html:32 | – | The class `with-codes` on the composition table has no rule and no use. | open |

Verdict: blocked
