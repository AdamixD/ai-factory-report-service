---
description: "Tasks of US-04: create a bill of materials in CSV"
---

# Tasks: Create a bill of materials in CSV

**Input**: `specs/038-bom-csv/` (spec.md, plan.md)

**Tests**: requested by the spec (acceptance scenarios, SC-001..SC-005); each story's tests are listed with it.

## Phase 1: Setup

- [x] T001 Move TEMPLATES, TemplateNotFound and current_version() from api/app/rendering/pdf.py to api/app/rendering/versions.py; pdf.py imports them (plan 3)
- [x] T002 [P] formats.day_iso (a time in Europe/Warsaw as yyyy-mm-dd) in api/app/rendering/formats.py (FR-005)

## Phase 2: Foundational

- [x] T003 Shared report creation in api/app/reports/creation.py (size check file-too-large, Report and ReportFile rows, commit, report_created log); api/app/recipe_cards/service.py calls it; the file limit test in api/tests/test_recipe_cards_api.py patches the new module (plan 6)
- [x] T004 [P] CSV renderer api/app/rendering/csv_report.py: write (";" separator, LF, QUOTE_MINIMAL, padding to the column count, UTF-8 without BOM), text (apostrophe prefix), load (bom.toml of the current version) (FR-003, FR-006, FR-007, plan 4)
- [x] T005 [P] Template api/app/templates/bill_of_materials/v1/bom.toml: header cells with {currency}, RAZEM, the three footer lines, the component type labels (FR-006, plan 2)
- [x] T006 Schemas BomLine and BillOfMaterialsInput in api/app/bills_of_materials/schemas.py on BomLineValue and BomTotal, strict; BR-11 as a field validator of total_value (pointer /totalValue); qty as JsonInt ≥ 1 (FR-008, FR-009, plan 1)

## Phase 3: User Story 1 – blade-maker gets the bill of materials (P1)

- [x] T007 [US1] api/app/bills_of_materials/service.py: rows() in the order of FR-06, file_name(), BillOfMaterialsService.create() through create_report (FR-001, FR-002, FR-004, FR-010)
- [x] T008 [US1] api/app/bills_of_materials/router.py (createBillOfMaterials, BillOfMaterials.Writer, body limit, responses of the canon) and its inclusion in api/app/routes.py; docstring of api/app/bills_of_materials/__init__.py
- [x] T009 [US1] contracts/openapi.yaml: remove x-planned: US-04, 0.4.0, the file's format in the description of createBillOfMaterials (FR-012)
- [x] T010 [P] [US1] Test data api/tests/bom_data.py: the reference input (SRC-04@v1 as the contract corrects it), builders, the bytes of SRC-06@v1
- [x] T011 [US1] Unit tests in api/tests/test_bills_of_materials.py: the reference renders SRC-06@v1 byte for byte apart from the date and the template line; amounts 12.5, 0, 1234.5; every component type label; the date in Europe/Warsaw around midnight UTC; file_name; template version 1 current (SC-001)
- [x] T012 [US1] End-to-end tests (db) in api/tests/test_bills_of_materials_api.py: 201 with Location and the metadata (csv, no page count, version 1, 30 days, cfg-0042.csv); the download's bytes, text/csv and Content-Disposition; 200 lines within 3 s (SC-005); no log entry carries a text or an amount (FR-013)

## Phase 4: User Story 2 – inconsistent or invalid inputs are refused (P1)

- [x] T013 [US2] Schema tests in api/tests/test_bills_of_materials.py: each field's bounds, unknown and misnamed fields (type, width, quantity of SRC-04@v1), numbers in place of decimal strings, three decimals, closed list, currency, qty 0, "1", 1.5 and true refused (1.0 is a JSON integer and accepted), 0 and 201 lines; the total one cent off at /totalValue; a line whose value is not qty × unit cost accepted (FR-008, FR-009)
- [x] T014 [US2] End-to-end tests in api/tests/test_bills_of_materials_api.py: 422 with pointer and code for the total and for schema errors, no report created; the vector bom-total-equals-lines still passes (SC-002)

## Phase 5: User Story 3 – only allowed consumers (P1)

- [x] T015 [US3] End-to-end tests in api/tests/test_bills_of_materials_api.py: 401 without a token, 403 with RecipeCard.Writer only, 404 for another consumer's report metadata and file, no report created on 401 or 403

## Phase 6: User Story 4 – text in the file is safe to open (P2)

- [x] T016 [US4] Unit tests in api/tests/test_bills_of_materials.py: ";", a double quote, a line break and CR quoted per RFC 4180 and read back by csv.reader as 7 columns; =, +, -, @, tab and CR prefixed with an apostrophe in part number and description, quoted when needed; the configuration name in the footer not prefixed; Polish letters as UTF-8 (FR-006, FR-007, SC-003)

## Phase 7: Polish

- [x] T017 docs/structure.md (the slice, csv_report.py, versions.py, creation.py, template bom v1) and docs/tech.md (CSV reports)
- [x] T018 Run the checks of plan.md, the contract gates, the database checks and the breaking-change check

## Dependencies

T001 → T004; T002 → T007; T003, T004, T005, T006 → T007 → T008 → T009; T010 → T011, T012; T007 → T011, T013, T016; T008 → T012, T014, T015; T011..T016 → T017 → T018.

## Implementation strategy

US1 first (the reference file end to end), then the refusals (US2, US3) and the safe text (US4); all four are P1/P2 parts of one story and ship together in one pull request.
