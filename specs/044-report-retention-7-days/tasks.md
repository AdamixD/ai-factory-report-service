---
description: "Tasks of US-07: keep a report's file for 7 days after it became available"
---

# Tasks: Keep a report's file for 7 days after it became available

**Input**: `specs/044-report-retention-7-days/` (spec.md, plan.md)

**Tests**: requested by the spec (acceptance scenarios, SC-001..SC-005, PO Q1's test of a report migrated past its new expiry); each story's tests are listed with it.

## Phase 1: Setup

- [x] T001 Model change (af-derive-model, "our model" kind) in docs/data-model.md: `report.expiry_ts` rule "7 days after generation_ts, when the report became available (BR-08)" and origin FR-24, BR-08, SRC-02@v2 §4.1; `report.generation_ts` definition "the moment the report was rendered and became available"; `report.report_status_code` origin FR-24 for FR-13; `report_file.file_bin` "for the report's 7 days"; the introduction names CR-003's retention (plan 1, 4)
- [x] T002 Regenerate docs/generated/schema.sql and docs/generated/data-model/ (`scripts/data_model_ddl.py`, `data_model_package.py`, `data_model_diagram.py`), each `--check` passes; the diagrams are unchanged (plan 4)

## Phase 2: Foundational

- [x] T003 `RETENTION = timedelta(days=7)` and FR-24 in the docstrings of api/app/reports/retention.py, api/app/reports/service.py, api/scripts/purge_reports.py (FR-001, plan 1, 2)

## Phase 3: User Story 1 – a new report is kept for 7 days (P1)

- [x] T004 [P] [US1] Unit tests in api/tests/test_reports.py: retention is 7 days and the record one year more; the state at the expiry time and one year later (FR-001, FR-003)
- [x] T005 [P] [US1] End-to-end tests (db) in api/tests/test_recipe_cards_api.py and api/tests/test_bills_of_materials_api.py: `expiryTs - generationTs` is exactly 7 days (SC-001)
- [x] T006 [US1] End-to-end tests (db) in api/tests/test_reports_api.py: a report aged just under 7 days serves its file; aged 7 days its metadata is `expired` and its file 410 without a purge; 404 at 7 days + one year (FR-002, FR-003, SC-002)
- [x] T007 [US1] contracts/openapi.yaml: `Report.expiryTs` description, `getReport` description, `x-fr` of getReport and downloadReportFile, `NotFound` and `Gone` descriptions cite FR-24; version 0.4.1 (FR-006, plan 5)

## Phase 4: User Story 2 – the purge applies the 7 days (P1)

- [x] T008 [US2] Tests (db) in api/tests/test_purge_reports.py: reports built from their generation time (`generation_ts + RETENTION`); generated 7 days before the run → file deleted and expired; under 7 days → kept; one year past expiry → record deleted; a second run changes nothing (FR-004, SC-003)

## Phase 5: User Story 3 – reports stored before the change follow the same rule (P2)

- [x] T009 [US3] Migration api/migrations/versions/0003_retention_7_days.py: `expiry_ts = generation_ts + 7 days` for every report, the comments of `report.generation_ts`, `report.expiry_ts`, `report_file.file_bin` as docs/generated/schema.sql states them, the system user and the time in the audit columns of every changed row; downgrade: the comments of 0002 and `generation_ts + 30 days` only for reports stored as `available`, with the same audit columns (FR-005, plan 3)
- [x] T010 [US3] Tests (db) in api/tests/test_retention_migration.py on a throwaway database migrated to 0002: reports generated 2 days ago, 10 days ago (available, with its file) and 40 days ago (expired by the purge, no file) with 30-day expiries; after the upgrade every expiry is generation + 7 days, nothing is deleted, no status changes; the 10-day one reads expired with 410 until the purge deletes its file; the downgrade restores 30 days only for the available ones (FR-005, SC-004)

## Phase 6: Polish

- [x] T011 docs/tech.md Report retention row: 7 days after the report became available (generation time), FR-24, migration 0003 (Constitution II)
- [ ] T012 Run the checks of plan.md, the contract gates, the database checks, the schema comparison, the data model checks and the breaking-change check

## Dependencies

T001 → T002 → T009; T003 → T004, T005, T006, T008; T009 → T010; T004..T010 → T011 → T012. T007 is independent of the code.

## Implementation strategy

The model change first (it fixes the comments the migration writes), then the constant with its tests (US1, US2), then the migration (US3); all three stories ship together in one pull request.
