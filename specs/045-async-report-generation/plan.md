# Implementation Plan: Accept reports with 202 and render them asynchronously

**Branch**: `feat/45-async-report-generation` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/045-async-report-generation/spec.md`

## Summary

Both create operations validate as today, store the report as `queued` with its input and answer
202. A worker process (`python -m scripts.render_worker`, ADR-0002) takes queued reports from
PostgreSQL, renders them with the template version recorded at acceptance and ends each one
`available` or `failed`, deleting its input in the same transaction. Reads compute the timeout and
the expiry from the time; downloading a file too early answers 409. The purge also records
timeouts and deletes failed records one year after failure. Contract 0.5.0 (breaking), data model
with `report_input`, migration 0004.

## Technical Context

**Language/Version**: Python 3.14 (`api/.python-version`)

**Primary Dependencies**: FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, WeasyPrint (ADR-0001); no new dependency

**Storage**: PostgreSQL 16 (the service's own); new table `report_input`, new columns on `report`

**Testing**: pytest (database tests marked `db`), the contract gates, the schema comparison

**Target Platform**: Linux container (the managed image), two commands: the API and the worker

**Project Type**: web service (`api/`)

**Performance Goals**: acceptance p95 < 300 ms (NFR-10); available within 30 s of acceptance p95 for up to 50 pages (NFR-09)

**Constraints**: no change to a core-managed file (`api/compose.yaml`, `api/Dockerfile`, workflows, `scripts/serve.py`); input never logged or returned (NFR-11)

**Scale/Scope**: 20 requests per second per consumer (NFR-02); two consumers

## Constitution Check

- I Spec-Driven: full path (canon, model, code). Pass.
- II Living docs: `docs/data-model.md` and `docs/generated/` (af-derive-model), `docs/tech.md` (Asynchronous generation, Report retention), `docs/structure.md` (the worker command), the domain model already holds the lifecycle (CR-003). Pass.
- III Stable IDs: ADR-0002 from `scripts/next_id.py`; no new FR. Pass.
- IV Sources: SRC-02@v2 through FR-21..FR-27 and NFR-09..NFR-13; deprecated FR-01, FR-02, FR-04, FR-13, NFR-01, NFR-05..NFR-07 are no longer cited in the touched code, model and contract. Pass.
- V Stages: US-06 of E7 at P4. Pass.
- VI One canon: `contracts/openapi.yaml` 0.5.0, edited in place (no draft under `specs/`, as earlier features). Pass.
- VII Core-managed layers: no managed file changes (the worker is a product script). Pass.
- VIII Decisions recorded: PO answers in the spec's Clarifications; the mechanism in ADR-0002 (`proposed`, the maintainer decides). Pass.

## Decisions

1. **Model** (af-derive-model, "our model" with the requirement path taken by CR-003):
   - `report`: `acceptance_ts` (Timestamp, not null; the bound runs from it); `report_status_code`
     list Report Status gains `queued`, `generating`, `failed` (definitions rewritten, BR-06 dropped;
     closes R3-1 of 044's review); `generation_ts`, `expiry_ts`, `file_size_cnt` become nullable with
     the rule "null exactly until the report is rendered"; `error_code` (Code, list Report Error:
     `generation_timeout`, `file_too_large`, `generation_failed`; not null exactly when failed);
     `failure_ts` (Timestamp, null until failed; not exposed). Snake-case values by GR-DATA-008
     (PO informed 2026-12-10); the problem codes of the 409 stay kebab-case.
   - new `report_input` (technical, identifying child of `report`, 1 : 0..1, cascade):
     `input_json` (Structure, Class personal: a business secret that may hold the approver's name,
     as `report_file.file_bin` under CR-002), `trace_id` (Identifier, pattern of a W3C trace ID).
   - Regenerate `docs/generated/schema.sql`, the package and the diagrams; check the diagrams by eye.
2. **Migration 0004** (`api/migrations/versions/0004_async_generation.py`): add `acceptance_ts`
   nullable, set it to `generation_ts` for stored reports, set not null; add `error_code`,
   `failure_ts`; drop not null of `generation_ts`, `expiry_ts`, `file_size_cnt`; replace the status
   check; add the new checks; create `report_input`; comments as the regenerated `schema.sql`.
   Downgrade only for databases without queued/generating/failed reports (it deletes them first,
   as they cannot exist in 0.4.x). `scripts/schema_compare.py` proves model = migrations.
3. **States** (`app/reports/retention.py`): `GENERATION_BOUND = 120 s`; one function computes the
   state at `now` from the stored status and times: queued/generating past the bound → failed
   (`generation_timeout`), available past expiry → expired, expired/failed one year after
   expiry/failure → deleted (404). Reads never write.
4. **Acceptance** (`app/reports/creation.py` → `accept_report`): the services of both report types
   compute the file name and the current template version, dump the validated input
   (`model_dump(mode="json", by_alias=True)`) and call it; it inserts `report` and `report_input`
   with the trace ID of the request (`trace_id_var`) and logs `report_accepted` (ID, type; the consumer is on the report's end entry).
   Routers answer 202 with `Location`.
5. **Rendering** (`app/generation/service.py`, new domain without router): a registry from report
   type to a renderer `(input_json, template_version, generated_at) → Rendered(content, page_cnt)`
   in each type's service; `pdf.render` and `csv_report.load` take the recorded version
   (`versions.current_version` is used only at acceptance). The step: record timeouts; claim the
   oldest queued report within its bound (`FOR UPDATE SKIP LOCKED`), set `generating`, commit;
   render with the stored trace ID set on the log context; finish in one transaction as ADR-0002
   says (size check BR-13 → `file_too_large`; any exception → `generation_failed`, logged with the
   exception type only; past the bound → `generation_timeout`); delete `report_input`; log
   `report_generation_finished` with type, consumer subject, outcome, error code, `queue_ms`,
   `generation_ms` (NFR-13); every report recorded failed with a timeout (by the worker or the
   purge) gets the same end entry under its accepting trace ID (review R1-1), with `queue_ms`
   of the whole bound when it was queued and null when it was generating (its start is not stored). The file expires 7
   days after it was stored, when the report became available (FR-24; review R1-2).
6. **Worker** (`api/scripts/render_worker.py`): settings and JSON logs as the purge; the system user
   (`system_session`); a loop of steps, sleeping 1 s when nothing was done; `SIGTERM`/`SIGINT` set a
   stop flag checked between steps; `--once` runs one step (tests, operators). Exit 0 on stop.
7. **Reads** (`app/reports/service.py`): metadata with the computed state and error code;
   `file()` answers 409 `report-not-ready` (queued, generating; the router adds `Retry-After: 2`) or
   409 `report-failed`, 410 expired, 404 deleted/unknown/other consumer.
8. **Purge** (`repository.purge`): first record timeouts (and delete their input), then delete
   records one year past expiry or failure, then expire files as today; counts in `reports_purged`
   gain `reports_timed_out`.
9. **Contract 0.5.0**: createRecipeCard and createBillOfMaterials 202 (description, `Location`,
   x-fr FR-21/FR-22 instead of FR-01/FR-02, plus FR-25); `Report` gains `acceptanceTs` and
   `errorCode`, five states, nullable `generationTs`, `expiryTs`; getReport x-fr FR-23 instead of
   FR-04; downloadReportFile 409 `NotAvailable` with `Retry-After` and x-fr FR-27; `info.version` 0.5.0.
   Breaking: the pull request title carries `!` and the description says what consumers do.
10. **Tests**: `tests/report_requests.py` gains `render_all()` (runs worker steps until the queue is
    empty) so the existing end-to-end tests create, render, then read; new
    `tests/test_generation.py` (claim, finish, failures, timeout, concurrency, input deletion,
    trace ID and metrics log) and updates in `test_reports.py`, `test_reports_api.py`,
    `test_purge_reports.py`, the API tests of both report types (202, file too large now a failed
    report); a migration test for 0004.

## Project Structure

### Documentation (this feature)

```text
specs/045-async-report-generation/
├── spec.md
├── plan.md
├── tasks.md
├── review.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
contracts/openapi.yaml                       # 0.5.0
docs/data-model.md, docs/generated/          # af-derive-model
docs/adr/ADR-0002-…md, docs/adr/README.md    # proposed
docs/tech.md, docs/structure.md
api/app/reports/{models,retention,creation,repository,service,router,schemas}.py
api/app/generation/{__init__,service}.py     # the worker's step
api/app/recipe_cards/{router,service}.py
api/app/bills_of_materials/{router,service}.py
api/app/rendering/{pdf,csv_report}.py        # render a given version
api/migrations/versions/0004_async_generation.py
api/scripts/render_worker.py, api/scripts/purge_reports.py
api/tests/…
```

**Structure Decision**: the existing `api/` layout; one new domain package `app/generation/`
(service only: it has no endpoint and no table of its own; it uses `app.reports.repository`).

## Complexity Tracking

None.

## Stack fastapi (`api/`)

- **Contract**: POST `/v1/recipe-cards` createRecipeCard and POST `/v1/bills-of-materials`
  createBillOfMaterials 202 (401, 403, 413, 422, 429 unchanged); GET `/v1/reports/{reportId}`
  getReport 200 with the new Report; GET `/v1/reports/{reportId}/file` downloadReportFile adds 409.
- **Domain slice**: `app/reports/` (states, acceptance, reads, purge), `app/generation/service.py`
  (the step), the services of `app/recipe_cards/` and `app/bills_of_materials/` (accept and render).
- **Data**: `report` columns and `report_input` from `docs/data-model.md`; migration 0004 corrected
  by hand; not in production yet (no expand/contract needed, DocGen cutover 31.03.2027).
- **Upstreams**: none.
- **Tests**: as Decision 10; the gates and the schema comparison in `API database`.
- **Checks**: `uv run ruff check --ignore-noqa .`, `uv run ruff format --check .`, `uv run mypy`,
  `uv run lint-imports`, `uv run pytest`, `uv run python -m scripts.db_checks`,
  `uv run python -m scripts.gates all` in `api/`.
