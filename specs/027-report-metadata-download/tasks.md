---
description: "Tasks of US-03: read a report's metadata and download its file until it expires"
---

# Tasks: Read a report's metadata and download its file

**Input**: `specs/027-report-metadata-download/` (spec.md, plan.md)

## Phase 1: Setup

- [x] T001 Fold in #26: ADR-0001's More Information records the maintainer's acceptance (2026-12-09); the comments at api/app/rendering/pdf.py:1 and api/pyproject.toml:23 no longer call ADR-0001 proposed (FR-009)

## Phase 2: Foundational

- [x] T002 api/app/reports/retention.py: RETENTION (30 days, moved from api/app/recipe_cards/service.py), RECORD_RETENTION (365 days) and the effective status of a report at a time; unit tests in api/tests/test_reports.py (expiry exactly now included)
- [x] T003 [P] Rule report.read in api/app/authz.py (owner only, ReportAccess) with unit tests in api/tests/test_authz.py
- [x] T004 Repository api/app/reports/repository.py: find a report by uid with its owner's subject without loading the file; the file's bytes by report key

## Phase 3: User Story 1 – the creator downloads its report (P1)

- [x] T005 [US1] Service api/app/reports/service.py: ReportService.get and .file with 404 report-not-found and 410 report-expired, one log entry per read (FR-001, FR-002, FR-007)
- [x] T006 [US1] Router api/app/reports/router.py: getReport and downloadReportFile with require_role("Report.Reader"), problem_responses, Cache-Control: no-store, Content-Disposition and the format's media type; include in api/app/routes.py (FR-006)
- [x] T007 [US1] contracts/openapi.yaml: remove x-planned of getReport and downloadReportFile, Cache-Control on both 200 answers, 422 InvalidReportId for a reportId that is not a UUID, info.version 0.2.0 (FR-008)
- [x] T008 [US1] End-to-end tests (db) in api/tests/test_reports_api.py: create a card, read its metadata (same fields as the creation), download the same bytes with the headers; a CSV report row gets text/csv

## Phase 4: User Stories 2–4

- [x] T009 [P] [US2] Tests: another consumer's report and an unknown ID answer the same 404 on both operations; 401 without a token; 403 with RecipeCard.Writer only
- [x] T010 [US3] Purge: purge() in api/app/reports/service.py and the command api/scripts/purge_reports.py under the system user (FR-005)
- [x] T011 [US3] Tests (db) in api/tests/test_purge_reports.py and api/tests/test_reports_api.py: expired before and after the purge (200 expired, 410), more than one year past expiry (404) before and after, available unchanged, a second run changes nothing
- [x] T012 [P] [US4] Rate-limit test on a read: the 21st request in one second gets 429 (api/tests/test_rate_limit.py)

## Phase 5: Polish

- [x] T013 docs/tech.md (purge command, scheduled from E5) and docs/structure.md (reports slice, scripts/purge_reports.py)
- [x] T014 Run the checks of plan.md

## Dependencies

T002, T003, T004 → T005 → T006, T007 → T008, T009, T012; T004 → T010 → T011; T008..T012 → T013 → T014. T001 is independent.
