# Review record: 017-recipe-card-pdf

## Round 1 – 2026-12-09 – `e234333`

Axes: spec, standards, contract

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R1-1 | P1 | contract | contracts/openapi.yaml:4 | af-derive-model contract-rules "Version" | The canon changes (the `x-planned` marker of `createRecipeCard` goes, so the operation becomes available) but `info.version` stays 0.1.0; a non-breaking change bumps `y`, and the Sources row of spec.md names the version too. | fixed in `37b4afb` |
| R1-2 | P2 | spec | specs/017-recipe-card-pdf/tasks.md:36 | SC-001 | T014 is open: contract gate 3 fails (ST202 on the shares invariant) until core v0.3.4 is synced, so SC-001 and ADR-0001's confirmation are not shown by the branch. | carried: R2-1 |
| R1-3 | P2 | spec | docs/tech.md:55 | II | The "Audit columns" row names the user table `app_user`; this product's user table is `consumer` (`USER_TABLE` in api/app/core/db.py), and this story adds the first audited write. | fixed in `37b4afb` |
| R1-4 | P3 | standards | api/app/rendering/pdf.py:96 | – | `assert isinstance(content, bytes)` in application code vanishes under `python -O`; narrow with `cast` or raise an explicit error. | fixed in `37b4afb` |
| R1-5 | P3 | standards | api/tests/test_recipe_cards_api.py:23 | – | The API tests import `text_of` from another test module; move it to the shared helper `tests/recipe_card_data.py`. | fixed in `37b4afb` |
| R1-6 | P3 | standards | api/tests/test_recipe_cards.py:162 | – | The impossible-date assertion of `test_a_date_must_be_a_json_date` accepts either of two codes and validates twice; assert the one code produced. | fixed in `37b4afb` |
| R1-7 | P3 | spec | specs/017-recipe-card-pdf/plan.md:50 | plan.md | The plan's source tree does not name limits.py, rendering/formats.py, reports/schemas.py, the request-limit setting, main.py, licence-exceptions.toml, tests/contract/overrides.py or the tzdata and pypdf dependencies. | fixed in `37b4afb` |
| R1-8 | P3 | spec | api/tests/test_recipe_cards_api.py:153 | AC US3/1 | The 422 matrix checks that the expected (pointer, code) is among `errors[]`, not that one invalid field gives exactly one entry. | fixed in `37b4afb` |

Verdict: blocked

## Round 2 – 2026-12-09 – `37b4afb`

Axes: spec, standards, contract

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R2-1 | P2 | spec | specs/017-recipe-card-pdf/tasks.md:36 | SC-001 | T014 is open: contract gate 3 fails (ST202 on the shares invariant) until core v0.3.4 is synced, so SC-001 and ADR-0001's confirmation are not shown by the branch. | deferred: #22 |

Verdict: pass with remarks

## Round 3 – 2026-12-09 – `87aee1b`

Axes: spec, standards

Reviewers: subagent, claude-opus-5-5

No findings.

Verdict: pass

## Round 4 – 2026-12-09 – `a51bfc3`

Escalated: Zgoda na rundę 4

Scope: narrow

Axes: spec, standards

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R4-1 | P1 | spec | docs/adr/ADR-0001-render-pdf-reports-with-weasyprint-and-versioned-html-templates.md:2 | II | ADR-0001 is now accepted, but docs/tech.md:50, spec.md:21, spec.md:118, spec.md:131 and plan.md:12 still call it proposed or undecided. | fixed in `aaa9d61` |
| R4-2 | P2 | spec | docs/adr/ADR-0001-render-pdf-reports-with-weasyprint-and-versioned-html-templates.md:2 | AGENTS.md "Rules" | The maintainer's acceptance is recorded only in the commit subject; the ADR's More Information does not say who accepted it and when. | deferred: #26 |

Verdict: blocked

## Round 5 – 2026-12-09 – `aaa9d61`

Scope: narrow

Axes: spec, standards

Reviewers: subagent, claude-opus-5-5

No findings.

Verdict: pass
