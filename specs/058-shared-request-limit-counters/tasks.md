---
description: "Tasks of T-02: share the request limit's counters between API replicas"
---

# Tasks: Share the request limit's counters between API replicas

**Input**: `specs/058-shared-request-limit-counters/` (spec.md, plan.md)

**Tests**: requested by the spec (acceptance scenarios, edge cases, SC-001, SC-002, SC-004) and by
ADR-0003's confirmation; each story's tests are listed with it.

## Phase 1: Setup

- [x] T001 Model change (af-derive-model): concept "request count" in docs/domain-model.md and docs/GLOSSARY.md; table `request_cnt` (technical, Consumers) in docs/data-model.md (plan 1)
- [x] T002 Regenerate docs/generated/schema.sql and docs/generated/data-model/ (`scripts/data_model_ddl.py`, `data_model_package.py`, `data_model_diagram.py`), each `--check` passes; open both diagrams (GR-DATA-020) (plan 1)

## Phase 2: Foundational

- [x] T003 Model `RequestCount` in api/app/request_limit/models.py (plan 3)
- [x] T004 Migration api/migrations/versions/0005_request_count.py, `CREATE UNLOGGED TABLE` with the names and comments of schema.sql; `scripts.db_checks` passes (plan 2)
- [x] T005 Repository api/app/request_limit/repository.py: `count_call` (one upsert, system user as creator) and `delete_before`; db test of the atomic count, per subject and per second, and that the table is unlogged (plan 4)

## Phase 3: User Story 1 – one limit per consumer across every replica (P1)

- [x] T006 [US1] Dependency in api/app/core/rate_limit.py on the shared counter (commit before the operation, 429 with Retry-After: 1, no fail-open); api/app/main.py sets `app.state.rate_limit_per_second`; the in-memory `RateLimiter` goes (FR-001, FR-002, FR-003, FR-005, plan 5)
- [x] T007 [US1] api/tests/contract/overrides.py raises the limit on the shared counter (plan 7)
- [x] T008 [US1] api/tests/test_rate_limit.py marked `db`: the 21st create call and the 21st read in a second get 429 with a problem and Retry-After; another subject not refused; two application instances on one database share one limit (SC-001, SC-002); a counter of an earlier second does not count; a refused call is still counted; a database that cannot count answers a 500 problem (FR-005)

## Phase 4: User Story 2 – probes and unauthenticated calls stay outside (P2)

- [x] T009 [US2] Test in api/tests/test_rate_limit.py: with a limit of 1, probes answer 200 and calls without a token 401, and no counter row is stored (FR-004)

## Phase 5: User Story 3 – old counters are cleaned up (P3)

- [x] T010 [US3] The purge (api/app/reports/service.py, run by api/scripts/purge_reports.py) deletes windows older than one minute and logs `request_counts_deleted`; the script's docstring under 110 characters (045 R3-2) (FR-006, plan 6)
- [x] T011 [US3] Test in api/tests/test_purge_reports.py: old windows deleted, the current one kept, the count logged, a second run deletes nothing (SC-004)

## Phase 6: Polish

- [x] T012 045 R3-3 and R3-4 in api/tests/test_generation.py (plan 8)
- [x] T013 docs/tech.md: Request limit, Report retention (purge), Asynchronous generation (045 R3-1); docs/structure.md: `app/request_limit/` (FR-008, plan 9)
- [x] T014 Checks in api/: ruff, ruff format, mypy, lint-imports, pytest with `db`, `scripts.db_checks`, `scripts.gates all`; repository checks of AGENTS.md
- [ ] T015 R3-1..R3-4 of 045 recorded `fixed in <sha>` in this feature's review.md and the pull request description (045's directory is immutable); docs/roadmap.md T-02 `done` (plan 8, 9)
