---
description: "Tasks of US-05: accept and print the optional recipe card fields"
---

# Tasks: Accept and print the optional recipe card fields

**Input**: `specs/029-optional-card-fields/` (spec.md, plan.md)

## Phase 1: Setup

- [x] T001 Docstring of api/app/recipe_cards/__init__.py names FR-20 in place of FR-05 (leftover of #33)

## Phase 2: Foundational

- [x] T002 contracts/openapi.yaml through af-derive-model: rawMaterialCode on PhaseItem; approverName, supersededBy and deviations on RecipeCardInput; schema Deviation (subject, description); info.version 0.3.0; x-fr of createRecipeCard FR-20 in place of FR-05 (FR-002, FR-010)
- [x] T003 docs/data-model.md through af-derive-model: report_file.file_bin class personal and its definition (the approver's name for 30 days, CR-002); regenerate docs/generated/ (the column comment only); migration api/migrations/versions/0002_file_bin_personal.py sets the same comment (FR-011)
- [x] T004 api/app/recipe_cards/schemas.py: PhaseItem.raw_material_code, Deviation, RecipeCardInput.approver_name, superseded_by, deviations, optional and nullable, strict (FR-001, FR-002, FR-003, FR-008)

## Phase 3: User Story 1 – formula-maker prints its full recipe card (P1)

- [x] T005 [US1] Template api/app/templates/recipe_card/v2/ (card.html, card.css) from v1: column "Kod surowca", section "Odchylenia", approver's name on the approval line; context() in api/app/recipe_cards/service.py gives has_codes and deviations (FR-004, FR-005, FR-006, FR-009)
- [x] T006 [US1] Rendering tests in api/tests/test_recipe_cards.py: codes on all and on some items, the approver line, two deviations in order after the allergens and before the approval line, version 2 current

## Phase 4: User Stories 2–4

- [x] T007 [US2] Template v2: banner under the title and header row "Zastąpiona przez" when supersededBy is set; tests with and without it (FR-007)
- [x] T008 [P] [US3] Tests: an input without the fields, and with each null and deviations [], prints every line of SRC-05@v1 with "szablon recipe-card v2" and none of the new elements (SC-002)
- [x] T009 [P] [US4] Schema tests in api/tests/test_recipe_cards.py: each limit at its bound accepted and one over refused, empty texts, a deviation without subject or description or with an unknown field, 51 deviations, numbers in place of texts
- [x] T010 [US1] End-to-end tests (db) in api/tests/test_recipe_cards_api.py: 201 with every detail and templateVersionNum 2; 422 naming the field for an invalid value, no report created; no log entry carries the approver's name or a deviation (FR-012)
- [x] T011 [P] Edge cases in api/tests/test_recipe_cards.py: texts at their limits and 50 deviations print in full across pages, markup in the new texts printed as text

## Phase 5: Polish

- [x] T012 docs/structure.md and docs/tech.md where they name the template version or the card's fields
- [x] T013 Run the checks of plan.md, the contract gates and the breaking-change check

## Dependencies

T001 is independent. T002 → T004 → T005 → T006, T007 → T008, T010, T011; T004 → T009; T003 is independent; T005..T011 → T012 → T013.
