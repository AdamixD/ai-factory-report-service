---
description: "Tasks of US-06: accept reports with 202 and render them asynchronously"
---

# Tasks: Accept reports with 202 and render them asynchronously

**Input**: `specs/045-async-report-generation/` (spec.md, plan.md)

**Tests**: requested by the spec (acceptance scenarios, edge cases, SC-003..SC-006); each story's tests are listed with it.

## Phase 1: Setup

- [x] T001 ADR-0002 (af-adr, `proposed`, refines ADR-0001) and its index row with the new "Refined by" column in docs/adr/README.md (plan, ADR-0002)
- [x] T002 Model change (af-derive-model) in docs/data-model.md: `report.acceptance_ts`, `error_code`, `failure_ts`; nullable `generation_ts`, `expiry_ts`, `file_size_cnt` with their rules; Report Status with queued, generating, failed (BR-06 dropped); list Report Error; table `report_input` and its relationship; introduction for CR-003 (plan 1)
- [x] T003 Regenerate docs/generated/schema.sql and docs/generated/data-model/ (`scripts/data_model_ddl.py`, `data_model_package.py`, `data_model_diagram.py`), each `--check` passes; open both diagrams (GR-DATA-020) (plan 1)
- [x] T004 contracts/openapi.yaml 0.5.0: 202 of both create operations, Report (acceptanceTs, errorCode, five states, nullable rendering fields), getReport and downloadReportFile x-fr, 409 NotAvailable with Retry-After (FR-013, plan 9)

## Phase 2: Foundational

- [x] T005 Models in api/app/reports/models.py: the new and nullable columns, checks, `ReportInput` (plan 1)
- [x] T006 Migration api/migrations/versions/0004_async_generation.py with comments as schema.sql; `scripts.schema_compare` passes; migration test in api/tests/test_async_migration.py (stored reports get acceptance_ts = generation_ts, nothing else changes) (plan 2)
- [x] T007 States in api/app/reports/retention.py: `GENERATION_BOUND`, the computed state and error code at `now`; unit tests in api/tests/test_reports.py (FR-004, FR-005, plan 3)
- [x] T008 Render a recorded template version: `pdf.render(…, version)` and `csv_report.load(…, version)` in api/app/rendering/ with tests (BR-05, plan 5)

## Phase 3: User Story 1 – accepted at once, rendered in the background (P1)

- [x] T009 [US1] `accept_report` in api/app/reports/creation.py (report + report_input, trace ID, `report_accepted`); recipe card and bill of materials services accept and render; routers answer 202 with Location (FR-001, plan 4)
- [x] T010 [US1] The step in api/app/generation/service.py and the repository queries (claim with SKIP LOCKED, finish under lock, input deletion) (FR-002, FR-008, plan 5)
- [x] T011 [US1] Worker command api/scripts/render_worker.py (loop, `--once`, graceful stop) (FR-011, FR-012, plan 6)
- [x] T012 [US1] Tests: `render_all()` in api/tests/report_requests.py; api/tests/test_recipe_cards_api.py, test_bills_of_materials_api.py, test_reports_api.py create → 202 queued → render → available and download; api/tests/test_generation.py: generating state, recorded template version, two concurrent claims render once (SC-006), input deleted (SC-004); api/tests/test_render_worker.py: `--once` and the stop flag

## Phase 4: User Story 2 – failed with a reason (P1)

- [x] T013 [US2] Failures in the step: `generation_failed`, `file_too_large`, `generation_timeout` (finish past the bound, recorded timeouts) with failure time and input deleted; tests in api/tests/test_generation.py (FR-003, FR-004)
- [x] T014 [US2] Purge: record timeouts, delete failed records one year after failure; tests in api/tests/test_purge_reports.py (FR-004, FR-007)
- [x] T015 [US2] Reads compute the timeout without a worker; tests in api/tests/test_reports_api.py (SC-003)

## Phase 5: User Story 3 – 409 before availability (P2)

- [x] T016 [US3] `file()` 409 `report-not-ready` with Retry-After 2 and `report-failed` in api/app/reports/service.py and router.py; tests in api/tests/test_reports_api.py, no input in the answer (FR-006)

## Phase 6: User Story 4 – operators follow asynchronous work (P2)

- [x] T017 [US4] Trace ID of the accepting request on the worker's log entries and `report_generation_finished` with queue and generation times; tests with caplog in api/tests/test_generation.py, no input in any entry (FR-009, FR-010, SC-005)

## Phase 7: Polish

- [x] T018 docs/tech.md (Asynchronous generation row, Report retention, PDF reports, the worker command), docs/structure.md (the worker and `app/generation/`)
- [x] T019 Gate-3 fakes if needed in api/tests/contract/overrides.py; all checks of plan "Checks" and the repository checks of AGENTS.md pass
- [x] T021 Acceptance never renders (a test that POST returns before any rendering call); a local timing of acceptance p95 and time to available for a 50-page card, reported in the pull request description (SC-001, SC-002, NFR-09, NFR-10); measured 2026-12-10 on a laptop (Apple silicon), rendering after a warm-up: 5 pages 1.2 s, 39 pages 8.3 s, 51 pages (1950 items, a 191 kB body) 12.1 s, so with the worker's poll of at most 1 s a 50-page report is available in about 13 s, under NFR-09's 30 s; the automated check covers 5 pages within 30 s; acceptance p95 under 300 ms in `test_acceptance_answers_in_under_300_ms_at_the_95th_percentile`
- [ ] T020 Review (af-code-review) into specs/045-async-report-generation/review.md; consumer notice draft and handoff outside the repository
