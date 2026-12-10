# Implementation Plan: Keep a report's file for 7 days after it became available

**Branch**: `feat/44-report-retention-7-days` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/044-report-retention-7-days/spec.md`

## Summary

Retention goes from 30 days after generation to 7 days after the report became available (FR-24,
BR-08, SRC-02@v2 §4.1). Today a report becomes available when it is generated, so `expiry_ts`
stays `generation_ts + RETENTION` with `RETENTION = 7 days`; reads keep computing the state from
the time and the purge keeps its statements. A rule-only model change (af-derive-model, "our model"
kind, core ADR-0039) rewrites the rule of `report.expiry_ts`, the definition of
`report.generation_ts` (the moment the report became available) and the 30 days in
`report_file.file_bin`, and regenerates `docs/generated/`. Migration 0003 sets
`expiry_ts = generation_ts + 7 days` on every stored report and the changed column comments; it
deletes nothing and changes no stored status. The canon changes only descriptions and goes to 0.4.1.

## Technical Context

**Language/Version**: Python 3.14 (the stack's), FastAPI, SQLAlchemy 2, Alembic

**Primary Dependencies**: none new

**Storage**: PostgreSQL 16; `report`, `report_file`; no column, type, key or constraint changes, one data migration

**Testing**: pytest (unit: retention; `db`: creation through the API, reads, purge, the migration on a throwaway database), the contract gates, the schema comparison

**Target Platform**: the stack's container image; the migration runs with the others at start (`scripts/migrate.py`)

**Project Type**: web service

**Performance Goals**: the migration is one `UPDATE` over `report` (no production data yet)

**Constraints**: the check `expiry_ts > generation_ts` holds before and after; the migration never deletes or resurrects (PO Q1); reads never write (US-03)

**Scale/Scope**: 0 operations, 0 tables, 1 migration, 1 constant

## Constitution Check

- I Spec-Driven: full path (the canon and the model change). Pass.
- II Living docs: `docs/tech.md` Report retention (7 days from availability, FR-24); `docs/data-model.md` and `docs/generated/` by af-derive-model; `docs/structure.md` unchanged (no new file kind). Pass.
- III Stable IDs: no new ID. Pass.
- IV Sources: SRC-02@v2 §4.1 through FR-24 and BR-08; deprecated FR-13 is no longer cited in the touched code, model and contract. Pass.
- V Stages: US-07 of E7 at P4. Pass.
- VI One canon: `contracts/openapi.yaml` only (descriptions, x-fr, 0.4.1); no draft under `specs/`. Pass.
- VII Core-managed layers: no managed file changes. Pass.
- VIII Decisions recorded: PO answers in the spec's Clarifications; no ADR (no architectural decision: the mechanism of US-03 stands). Pass.

## Decisions

1. **Availability time is `generation_ts`** (PO Q2). `RETENTION = timedelta(days=7)` in `app/reports/retention.py`; `creation.py` keeps `expiry_ts = generated_at + RETENTION`. US-06 sets `generation_ts` when rendering ends and computes `expiry_ts` then.
2. **Reads and purge unchanged.** They compare `expiry_ts` with the time (US-03, decisions 1 and 5), so a shorter `expiry_ts` is all they need; only docstrings move from FR-13 to FR-24.
3. **Migration 0003** (PO Q1): `UPDATE report SET expiry_ts = generation_ts + interval '7 days' WHERE expiry_ts <> generation_ts + interval '7 days'`, and `COMMENT ON COLUMN` for `report.generation_ts`, `report.expiry_ts`, `report_file.file_bin` as the regenerated `schema.sql` states them. No delete, no status change: a report past its new expiry is answered expired (410) by the reads and cleaned by the next purge. Every changed row records the system user and the time of the migration in `audit_update_by_consumer_key` and `audit_update_ts`, as the purge does through the unit of work (review R1-1).
   **Downgrade**: comments back, and `expiry_ts = generation_ts + 30 days` only for reports still stored as `available` – an `expired` one may have lost its file to the purge and must not look available again; the changed rows record the system user as on the upgrade.
4. **The model change** is the "our model" kind with the requirement path already taken (CR-003, FR-24 accepted): `docs/data-model.md` rule, definition and origin; `docs/domain-model.md` already says 7 days (BR-08, lifecycle), no change. Regenerate DDL, package and diagrams; the diagrams do not change (no table or relationship).
5. **Contract 0.4.1**: `Report.expiryTs` "When the file is deleted, 7 days after the report became available (FR-24).", `getReport` and `downloadReportFile` `x-fr` FR-13 → FR-24, `getReport`'s description and the `NotFound` and `Gone` responses cite FR-24. Patch: no shape change (PO Q3). The PR title has no `!`; its description explains why (PO Q3) and carries `Not breaking:` only if `check_breaking.py` asks for it.
6. **No log, metric or setting change**: `reports_purged` stays; retention is a rule of the domain, not a setting.

## Project Structure

### Documentation (this feature)

```text
specs/044-report-retention-7-days/
├── spec.md
├── plan.md
├── tasks.md
├── review.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
docs/data-model.md                         # expiry_ts rule, generation_ts definition, file_bin 7 days, origins FR-24
docs/generated/schema.sql, data-model/     # regenerated (af-derive-model)
contracts/openapi.yaml                     # descriptions, x-fr FR-24, 0.4.1
api/app/reports/retention.py               # RETENTION = 7 days, FR-24
api/app/reports/service.py                 # docstrings FR-24
api/scripts/purge_reports.py               # docstring FR-24
api/migrations/versions/0003_retention_7_days.py   # data and comments
api/tests/test_reports.py                  # 7 days, record one year after
api/tests/test_recipe_cards_api.py         # expiryTs = generationTs + 7 days
api/tests/test_bills_of_materials_api.py   # the same for a CSV report, if it checks expiry
api/tests/test_reports_api.py              # expired at 7 days through the API
api/tests/test_purge_reports.py            # purge at 7 days; a report migrated past its new expiry
api/tests/test_retention_migration.py      # 0003 on a throwaway database: up and down
docs/tech.md                               # Report retention row
```

**Structure Decision**: no new slice or module; the reports slice of US-03 keeps retention.

## Complexity Tracking

None.

## Stack fastapi (`api/`)

- **Contract**: no operation changes; descriptions of `getReport` (GET `/v1/reports/{reportId}`) and `downloadReportFile` (GET `/v1/reports/{reportId}/file`), responses `NotFound` (404) and `Gone` (410), schema `Report.expiryTs`; version 0.4.1. No draft in `specs/044-report-retention-7-days/contracts/`.
- **Domain slice**: `api/app/reports/` – `retention.py` (constant), `service.py` (docstrings); `creation.py` unchanged.
- **Data**: no table or column; migration `0003` (data and comments, Decision 3); the schema comparison passes unchanged (no structural change). Not in production, so no expand/contract (GR-DATA-017).
- **Upstreams**: none.
- **Tests**: unit (`retention` 7 days and one year), `db` (creation's `expiryTs`, reads at 7 days, purge, migration up and down with a report past its new expiry that keeps its file and status until the purge), the gates.
- **Checks**: `uv run ruff check --ignore-noqa .`, `uv run ruff format --check .`, `uv run mypy`, `uv run lint-imports`, `uv run pytest`, `uv run python -m scripts.db_checks`, `uv run python -m scripts.gates all`.
