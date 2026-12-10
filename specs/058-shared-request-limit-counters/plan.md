# Implementation Plan: Share the request limit's counters between API replicas

**Branch**: `feat/58-shared-request-limit-counters` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/058-shared-request-limit-counters/spec.md`

## Summary

Move the request limit (NFR-02) from a per-instance, in-memory fixed window to a counter table in
the service's own PostgreSQL, as ADR-0003 decides: each authenticated `/v1` call runs one upsert that
returns the consumer's count in the current second of the database clock, commits it, and answers the
same 429 problem with `Retry-After: 1` over the limit. A new technical table `request_cnt` enters the
data model (af-derive-model), migration 0005 creates it unlogged, and the purge deletes windows older
than a minute. The open P3 remarks R3-1..R3-4 of 045 are fixed in the files touched.

## Technical Context

**Language/Version**: Python 3.13 (`api/.python-version`)

**Primary Dependencies**: FastAPI, SQLAlchemy 2 with pg8000 (ADR-0055), Alembic

**Storage**: PostgreSQL 16 of `api/compose.yaml` (locally and in CI); one new unlogged table

**Testing**: pytest; tests marked `db` on the compose PostgreSQL; contract gates (`scripts.gates`), `scripts.db_checks`

**Target Platform**: the existing container image (core US-26); nothing is deployed (E5)

**Project Type**: web service (`api/`)

**Performance Goals**: one small upsert per `/v1` call; at most ~40 counted calls per second today (ADR-0003); measured on the compose PostgreSQL (500 counts with their commit, 2026-12-10): median 1.9 ms, p95 2.5 ms per call, far inside NFR-10's 300 ms (SC-003)

**Constraints**: acceptance p95 under 300 ms (NFR-10); no change to a core-managed file (`.factory/manifest.json`); contract 0.5.0 unchanged

**Scale/Scope**: two consumers; at most one counter row per consumer and second of use

## Constitution Check

- I Spec-Driven: full path (model, migration, code). Pass.
- II Living docs: `docs/data-model.md`, `docs/domain-model.md`, `docs/GLOSSARY.md` and `docs/generated/`
  (af-derive-model); `docs/tech.md` (Request limit; Asynchronous generation for 045 R3-1; Report
  retention for the purge); `docs/structure.md` (the new module); the roadmap's T-02 row `done`. Pass.
- III Stable IDs: no new FR, NFR or ADR; ADR-0003 is cited. Pass.
- IV Sources: NFR-02 (SRC-02@v1 §1.2, SRC-02@v2 §1.4) through the register. Pass.
- V Stages: T-02 of E5 at P5. Pass.
- VI One canon: `contracts/openapi.yaml` unchanged (the 429 is already declared). Pass.
- VII Core-managed layers: no managed file changes; managed tests build their own routers without the
  limiter. Pass.
- VIII Decisions recorded: the PO's answers of T-02 grilling round 1 in the spec's Clarifications; the
  store in the accepted ADR-0003. Pass.

## Decisions

1. **Model** (af-derive-model, "our model", a task – NFR-02's wording does not change):
   - new concept **request count** in `docs/domain-model.md` (Concepts; system of record report-service;
     stored until the first purge more than a minute after its second) and `docs/GLOSSARY.md`, with
     one definition, the database clock's second;
   - new table `request_cnt` (Kind `technical`, subject area Consumers, not exposed):
     `request_cnt_key` (Surrogate Key, PK), `subject_id` (Identifier, length 1..100: the token
     subject, as `consumer.subject_id`; no FK – a consumer that only reads has no consumer row),
     `window_ts` (Timestamp: the start of the whole second of the database clock), `call_cnt`
     (Count, >= 1), AK1 = (`subject_id`, `window_ts`); the two audit create columns of a technical table
     (GR-DATA-006), written as the system user (resolved by `app.core.audit`). The model's
     introduction says the table is unlogged; its definition stays the glossary's meaning.
   - Regenerate `docs/generated/schema.sql`, the package and the diagrams; the logical diagram leaves
     technical tables out, the physical one shows it; check both by eye.
2. **Migration 0005** (`api/migrations/versions/0005_request_count.py`): `CREATE UNLOGGED TABLE
   request_cnt (…)` with the constraint and index names of `schema.sql` (pk, ak1, ck, the audit FK and
   its `if1` index) and the comments from the model; downgrade drops it. Additive: the previous release
   keeps working while it runs (expand only). `schema_compare` does not compare persistence, so the
   generated `CREATE TABLE` and the migration's `UNLOGGED` agree for the gate; `docs/tech.md` says so.
3. **Model class** `RequestCount` in `api/app/request_limit/models.py` (a new small domain package,
   so `schema_compare` and `db_checks` find it through `app`), equal to the migration.
4. **Counting** (`api/app/request_limit/repository.py`, the only queries):
   `count_call(session, subject, creator) -> int` runs
   `INSERT INTO request_cnt (subject_id, window_ts, call_cnt, audit_create_by_consumer_key)
   VALUES (:subject, date_trunc('second', statement_timestamp()), 1, :system)
   ON CONFLICT ON CONSTRAINT ak1_request_cnt DO UPDATE SET call_cnt = request_cnt.call_cnt + 1
   RETURNING call_cnt` (SQLAlchemy Core `insert().on_conflict_do_update()`); `:system` is the system
   user's key from `system_user_key(session)`, which asks `app.core.audit` (`system_session`,
   `user_key`) on the request's connection without binding the request's session; the dependency
   caches it in `app.state.system_user_key`. `delete_before(session, moment) -> int` deletes windows
   older than `moment`.
5. **Dependency** (`api/app/core/rate_limit.py`, the product's): `rate_limit(request, principal,
   session: Depends(get_session))` calls `count_call`, **commits** the session at once (the count
   persists whatever the operation then does, ADR-0003; FastAPI caches `get_session` per request, so
   the operation gets the same session in a fresh transaction), and over `request.app.state
   .rate_limit_per_second` raises the 429 problem with `Retry-After: 1`, logging `rate_limited` with
   the limit (never the subject's token). The in-memory `RateLimiter` class goes; `create_app` sets
   `app.state.rate_limit_per_second` from `RATE_LIMIT_PER_SECOND` (`Field(ge=1)` in `Settings`). A
   database error propagates to the 500 problem (no fail-open). Because the dependency takes
   `get_session`, every override of it (the `db` tests, gate 3) points the counter at that test database.
6. **Purge** (`app.reports.service.purge`, run by `api/scripts/purge_reports.py`): after retention,
   `delete_before(session, now - 1 minute)` with the purge's own `now` (the database and the
   application share the clock within the second; tests move `now`), and `request_counts_deleted` in
   the `reports_purged` log entry; still idempotent; the script's docstring rewrapped under 110
   characters (045 R3-2).
7. **Gate 3 and the shared test fixture**: `api/tests/contract/overrides.py` (the product's) sets
   `app.state.rate_limit_per_second` to 1 000 000 (the counter now runs on the contract test
   database); so does the `app` fixture of `api/tests/conftest.py`, because the counts of one subject
   now add up across quick tests within a second of the shared test database;
   `tests/test_rate_limit.py` makes its own applications with the setting's limit.
8. **045 remarks**: R3-1 in `docs/tech.md` (Asynchronous generation: `queue_ms` is null for a report that
   timed out while generating, `generation_ms` for one that timed out while queued); R3-3 and R3-4 in
   `api/tests/test_generation.py` (the f-string built in a local variable; the comment names
   `varchar(200)`); R3-2 with decision 6. `specs/045-async-report-generation/` is immutable
   (constitution II, CI `Spec artefacts`): each remark is recorded `fixed in <sha>` in this feature's
   `review.md` (round 1, "Folded-in remarks") and in the pull request description.
9. **Docs**: `docs/tech.md` Request limit (shared counter, statement, commit before the operation, no
   fail-open, unlogged, purge clean-up; "one instance until E5" goes), Report retention (the purge also
   deletes old counters); `docs/structure.md` (`app/request_limit/`); roadmap T-02 `done` before the
   final review round.

## Project Structure

### Documentation (this feature)

```text
specs/058-shared-request-limit-counters/
├── spec.md
├── plan.md
├── tasks.md
├── checklists/requirements.md
└── review.md          # af-code-review rounds
```

### Source Code (repository root)

```text
docs/domain-model.md, docs/GLOSSARY.md, docs/data-model.md   # request count / request_cnt
docs/generated/schema.sql, docs/generated/data-model/          # regenerated
docs/tech.md, docs/structure.md, docs/roadmap.md
api/app/request_limit/__init__.py
api/app/request_limit/models.py          # RequestCount
api/app/request_limit/repository.py      # count_call, delete_before
api/app/core/rate_limit.py               # the dependency on the shared counter
api/app/main.py                          # app.state.rate_limit_per_second
api/app/core/settings.py                 # RATE_LIMIT_PER_SECOND at least 1
api/app/reports/service.py               # the purge deletes old counts
api/migrations/versions/0005_request_count.py
api/scripts/purge_reports.py             # deletes old windows (R3-2)
api/tests/test_rate_limit.py             # db: shared counter, two instances, probes, reads
api/tests/test_purge_reports.py          # old windows deleted, counted
api/tests/test_generation.py             # R3-3, R3-4
api/tests/contract/overrides.py          # gate 3 limit
api/tests/conftest.py                    # the app fixture's limit
```

**Structure Decision**: the counter is a small domain package `app/request_limit/` (model and
repository); the FastAPI dependency stays in `app/core/rate_limit.py`, which `app/routes.py` and the
routers already import.

## Stack fastapi (`api/`)

- **Contract**: unchanged; every `/v1` operation keeps its 429 (`limited_response()`), gate 3's override
  keeps the limit out of Schemathesis' way.
- **Domain slice**: `app/request_limit/` has no router, schema or service: the limit is a router-level
  dependency of `/v1` (`app/routes.py`), its only rule the comparison with the setting.
- **Data**: `request_cnt` from `docs/data-model.md`; migration 0005 (expand only, unlogged).
- **Upstreams**: none.
- **Tests**: `tests/test_rate_limit.py` becomes `db`-marked: the 21st call in a second gets 429 (create
  and reads), another subject is not refused, two application instances on one database share one limit
  (ADR-0003 confirmation), the next second is allowed again (a counter row aged by the test), probes and
  401s are not counted, a refused call is still counted, a database that cannot count gives a 500 problem;
  `tests/test_purge_reports.py`: old windows deleted and counted, idempotent. Repository test of the
  upsert's atomic count.
- **Checks**: `uv run ruff check --ignore-noqa .`, `uv run ruff format --check .`, `uv run mypy`,
  `uv run lint-imports`, `uv run pytest` (with `db`), `uv run python -m scripts.db_checks`,
  `uv run python -m scripts.gates all`.

## Complexity Tracking

None.
