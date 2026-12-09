---
description: "Tasks of T-01: data model and contract 0.x"
---

# Tasks: Data model and contract 0.x

**Input**: `specs/009-data-model-contract/` (spec.md, plan.md)

## Phase 1: Requirements (CR-001)

- [x] T001 Record CR-001 in docs/requirements/changes.md and FR-18, FR-19 in docs/requirements/requirements.md
- [x] T002 [P] Update docs/domain-model.md, docs/GLOSSARY.md, docs/product.md and docs/roadmap.md for CR-001

## Phase 2: User Story 2 – the data model (P2)

- [x] T003 [US2] Add the Count domain and the data-model block (docs/data-model-domains.csv, docs/data-model-abbreviations.csv, .factory/factory.yaml)
- [x] T004 [US2] Write docs/data-model.md (consumer, report, report_file, three validation rules)
- [x] T005 [US2] Generate docs/generated/schema.sql, docs/generated/data-model/ and the diagrams; run the three --check and look at both diagrams

## Phase 3: User Story 3 – the vectors (P3)

- [x] T006 [P] [US3] Write tests/vectors/recipe-card-shares-sum.json (BR-10, FR-09)
- [x] T007 [P] [US3] Write tests/vectors/bom-total-equals-lines.json (BR-11, FR-10)

## Phase 4: User Story 1 – the canon (P1)

- [x] T008 [US1] Add US-01..US-04 to docs/roadmap.md as the x-planned items of P4
- [x] T009 [US1] Write contracts/openapi.yaml 0.1.0 (four operations, roles, Problem Details, x-invariants)
- [x] T010 [US1] Validate: openapi-spec-validator, check_contract.py, check_vectors.py

## Phase 5: Backend vector runner

- [x] T011 [US3] Add `IngredientShares` (api/app/recipe_cards/schemas.py) and `BomTotal` (api/app/bills_of_materials/schemas.py, canon field names) and register both vectors in api/app/invariants.py; run the backend checks

## Phase 6: Review round 1 fixes and coverage

- [x] T012 [US1] Check SC-002 and AC US1/2: every FR that is not deprecated is named by an operation's `x-fr`, a column's Origin or a roadmap item. Result (2026-12-09): FR-01..FR-10, FR-12, FR-13, FR-16, FR-18 and FR-19 are in `x-fr` and the roadmap; FR-11, FR-14 and FR-15 (replaced or withdrawn by CR-001) and FR-17 (Could, E6) only in the roadmap; every operation names its role and its `x-planned` item.

## Dependencies

T001 → T002 → T004; T003 → T005; T006, T007 → T009; T008 → T009 → T010; T006, T007 → T011; T010, T011 → T012.
