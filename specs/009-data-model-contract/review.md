# Review record: 009-data-model-contract

## Round 1 – 2026-12-09 – `30fb4d5`

Axes: spec, standards, contract, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R1-1 | P1 | data | docs/data-model.md:47 | core ADR-0038; FR-04 | `report.file_size_cnt` and its 10 MB limit trace to no FR, BR or source: "T-01 decision 3" is not an allowed Origin, and the field reaches the contract as `fileSizeCnt`. | fixed in `5819e0e` |
| R1-2 | P1 | data | docs/data-model.md:50 | core ADR-0038 | `report_file` says `Concept: report` with a definition that is not the GLOSSARY meaning of report; no concept "report file" exists in the glossary or the domain model. | fixed in `5819e0e` |
| R1-3 | P2 | standards | docs/data-model.md:57 | GR-DATA-018 | Files up to 10 MB live in the row; the deviation is recorded only in plan.md, not in `docs/`. | fixed in `5819e0e` |
| R1-4 | P2 | data | docs/data-model.md:19 | core ADR-0038 | `app_user` and `subject_id` are synonyms of the GLOSSARY terms consumer and client ID; the user table can be renamed. | fixed in `5819e0e` |
| R1-5 | P2 | data | docs/data-model.md:40 | BR-07; FR-01; FR-02 | Nothing ties `format_code` to `report_type_code`. | fixed in `5819e0e` |
| R1-6 | P2 | data | docs/data-model.md:42 | core ADR-0038 | BR-03, BR-06, BR-09, BR-10, BR-11 and BR-12 are cited by no `check:`, `rule:` or Origin of the data model. | carried: R2-2 |
| R1-7 | P2 | contract | contracts/openapi.yaml:48 | NFR-03 | The two POST operations do not declare the 413 of a body over 1 MB. | fixed in `5819e0e` |
| R1-8 | P2 | contract | api/app/recipe_cards/schemas.py:25 | FR-04 (spec) | The error types `shares_not_100` and `total_not_sum_of_lines` differ from the codes of the canon and the vectors; the 422 handler writes the type into `errors[].code`. | fixed in `5819e0e` |
| R1-9 | P2 | standards | api/app/bills_of_materials/schemas.py:24 | – | `BomTotals` has a shape no endpoint accepts (`lineValues`), unlike the canon's `BillOfMaterialsInput`. | fixed in `5819e0e` |
| R1-10 | P2 | spec | contracts/openapi.yaml:384 | Clarifications | Upper limits no clarification asks for: `qty` maximum, digit bounds of `batchSize.value`, `massGrams`, `Money` and `templateVersionNum`. | fixed in `5819e0e` |
| R1-11 | P2 | spec | specs/009-data-model-contract/tasks.md:29 | AC US1/2; SC-002 | No check of `x-fr` coverage is recorded. | fixed in `5819e0e` |
| R1-12 | P3 | standards | api/app/recipe_cards/schemas.py:27 | – | The sum of the shares is computed twice. | fixed in `5819e0e` |
| R1-13 | P3 | standards | docs/requirements/changes.md:15 | – | CR-001 travels in this `feat` pull request instead of a `docs` one. | carried: R2-3 |
| R1-14 | P3 | spec | docs/requirements/changes.md:15 | CR-001 Impact | The Impact of CR-001 does not list the new GLOSSARY term role. | fixed in `5819e0e` |
| R1-15 | P3 | data | docs/domain-model.md:22 | FR-001 (spec) | The domain model says the consumer is not stored, while the data model keeps it as the user table. | fixed in `5819e0e` |
| R1-16 | P3 | data | docs/data-model.md:46 | FR-04; BR-07 | Nothing ties a null `page_cnt` to `format_code` csv. | fixed in `5819e0e` |

Verdict: blocked

## Round 2 – 2026-12-09 – `5819e0e`

Axes: spec, standards, contract, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R2-1 | P1 | data | docs/data-model.md:30 | core ADR-0068; docs/tech.md:43 | Renaming the user table's `subject_id` to `client_id` breaks the managed audit convention: `api/app/core/audit.py` finds the caller by `subject_id`, and the baseline migration refuses a user table without it. | fixed in `a1388b3` |
| R2-2 | P2 | data | docs/data-model.md:6 | core ADR-0038 | BR-10, BR-11 and BR-12 are cited only in prose, not in a `check:`, `rule:` or Origin. | fixed in `a1388b3` |
| R2-3 | P3 | standards | docs/requirements/changes.md:15 | – | CR-001 travels in this `feat` pull request instead of a `docs` one. | carried: R3-1 |
| R2-4 | P3 | data | docs/domain-model.md:59 | – | BR-13 mixes the 10 MB business limit with the storage decision, which belongs to the data model. | fixed in `a1388b3` |
| R2-5 | P3 | spec | specs/009-data-model-contract/spec.md:78 | FR-002 (spec) | FR-002 and the Assumptions do not mention the 413 the POST operations now declare. | fixed in `a1388b3` |

Verdict: blocked

## Round 3 – 2026-12-09 – `a1388b3`

Axes: spec, standards, contract, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R3-1 | P3 | standards | docs/requirements/changes.md:15 | – | CR-001 travels in this `feat` pull request instead of a `docs` one; kept on purpose, so that the product owner accepts CR-001 together with the contract it shapes. | open |

Verdict: pass with remarks

## Round 4 – 2026-12-09 – `dc44379`

Kind: technical – base merge: merging develop after #13 (product grilling with CR-001 accepted) conflicted in five docs; develop's versions were taken and this branch's additions re-applied.

Scope: narrow

Axes: spec, standards, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R4-1 | P2 | spec | docs/requirements/changes.md:15 | SC-003; FR-005 (spec) | After the merge CR-001, FR-18 and FR-19 come from develop; SC-003, FR-005 and plan.md still describe recording CR-001 in this change, and R3-1 is moot. | deferred: #14 |
| R4-2 | P3 | standards | docs/requirements/changes.md:15 | – | The resolution adds "role" to the Impact of the accepted CR-001 row without a note of who changed it. | open |

Verdict: pass with remarks
