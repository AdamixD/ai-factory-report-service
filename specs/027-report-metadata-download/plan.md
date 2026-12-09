# Implementation Plan: Read a report's metadata and download its file until it expires

**Branch**: `feat/27-report-metadata-download` | **Date**: 2026-12-09 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/027-report-metadata-download/spec.md`

## Summary

Build `GET /v1/reports/{reportId}` (`getReport`) and `GET /v1/reports/{reportId}/file`
(`downloadReportFile`) on the fastapi stack as the reports slice: the service reads a report by
its public ID, applies the ownership rule through `authorize()` (another consumer's report answers
404 like an unknown one), computes the report's state from its expiry time (expired from
`expiry_ts` on; deleted, so 404, one year after it), and returns the metadata or the file with
`Cache-Control: no-store`. An idempotent purge command marks expired reports, deletes their files
and deletes records one year past expiry under the system user. The canon loses both
`x-planned: US-03` markers, documents `Cache-Control` on both 200 answers and 422 for a `reportId` that is not a UUID, and goes to 0.2.0. #26
is folded in: ADR-0001's acceptance note and two stale comments.

## Technical Context

**Language/Version**: Python 3.14 (the stack's), FastAPI, Pydantic 2, SQLAlchemy 2
**Primary Dependencies**: none new
**Storage**: PostgreSQL 16; `report` and `report_file` from US-02, no schema change
**Testing**: pytest (service and authz unit tests, `db` end-to-end and purge tests), contract gates 1 and 3, the database checks
**Target Platform**: the stack's container image (`api/Dockerfile`); the purge runs in the same image as `python -m scripts.purge_reports`
**Project Type**: web service
**Performance Goals**: a read is one indexed query by `report_uid` (`ak1_report`)
**Constraints**: GR-AUTH-004 (Report.Reader), GR-ERR-003 (problems), GR-LOG (one JSON entry per read), NFR-05 (no contents in logs), FR-12 (no existence oracle)
**Scale/Scope**: 2 operations, 1 command, 0 tables

## Constitution Check

- I Spec-Driven: full path. Pass.
- II Living docs: `docs/tech.md` gets the purge command and its schedule (E5); `docs/structure.md` the reports slice and `api/scripts/purge_reports.py`. Pass.
- III Stable IDs: no new ID. Pass.
- IV Sources: retention cites SRC-02@v1 §4.1 through FR-13 and BR-08. Pass.
- V Stages: US-03 of E3 at P4. Pass.
- VI One canon: `contracts/openapi.yaml` only (markers, `Cache-Control`, 0.2.0); no draft under `specs/`. Pass.

## Decisions

1. **State from time.** `effective_status(report, now)`: `expired` when `expiry_ts <= now`, else the stored status; `gone` (answered as 404) when `expiry_ts + 1 year <= now`. The stored `report_status_code` is what the purge writes; reads never write (a GET changes nothing, and the reader has no write rights).
2. **Ownership through `authorize()`.** The repository returns the report with its owner's `subject_id`; `authorize(principal, "report.read", ReportAccess(owner_subject))` allows the owner only. The service answers a refusal with the same `NotFound` problem as an unknown ID (FR-12), so it calls `authorize()` directly instead of `ensure()` (whose refusal is 403).
3. **One year** is `timedelta(days=365)`, next to `RETENTION` (30 days) in `app/reports/retention.py`, which both the recipe card service and the reports service import.
4. **The file is read only for a download**: the report query never loads `file_bin` (`raiseload`); the download reads the bytes in a second query.
5. **Purge** (`app/reports/service.py`, `purge(session, now)`; the statements in the repository): in one transaction under `system_session`, delete reports past expiry + 1 year (their files cascade), delete the files of reports past expiry, and mark those reports expired through the unit of work, so the audit columns record the system user. A second run finds nothing. `scripts/purge_reports.py` configures logging, opens a session, runs it, commits and logs `reports_purged` with the three counts; exit 0.
6. **Problems**: 404 `report-not-found`, 410 `report-expired`, as `DomainError` codes (kebab-case like US-02's `file-too-large`). A `reportId` that is not a UUID is the framework's 422 before any lookup; gate 1 showed the canon lacked it, so the canon declares 422 `InvalidReportId` on both operations (an addition, not breaking, so the canon's minor version rises: 0.2.0).
7. **Log**: `report_read` and `report_file_read` with `report_uid` and `outcome` (200, 404, 410); a 404 logs the requested ID only.

## Project Structure

### Documentation (this feature)

```text
specs/027-report-metadata-download/
├── spec.md
├── plan.md
├── tasks.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
contracts/openapi.yaml                  # remove x-planned of getReport, downloadReportFile; Cache-Control on both 200s; 0.2.0
api/app/reports/retention.py            # RETENTION, RECORD_RETENTION, effective status
api/app/reports/repository.py           # find by uid with owner subject; file bytes; purge statements
api/app/reports/service.py              # ReportService.get, .file; purge()
api/app/reports/schemas.py              # Report.from_row takes the status a read computes
api/app/reports/router.py               # GET /v1/reports/{reportId}, /file; require_role("Report.Reader")
api/app/authz.py                        # rule report.read: owner only
api/app/recipe_cards/service.py         # RETENTION from app/reports/retention.py
api/app/routes.py                       # include the reports router
api/scripts/purge_reports.py            # the purge command
api/tests/test_authz.py                 # the ownership rule
api/tests/test_reports.py               # effective status (unit)
api/tests/test_reports_api.py           # end to end (db): 200, 404, 410, 401, 403, headers, logs
api/tests/test_purge_reports.py         # purge (db): states, idempotence
api/app/rendering/pdf.py, api/pyproject.toml  # comments: ADR-0001 accepted (#26)
docs/adr/ADR-0001-*.md                  # More Information: accepted by the maintainer 2026-12-09 (#26)
docs/tech.md, docs/structure.md         # purge command, reports slice
```

**Structure Decision**: `app/reports/` becomes a full slice (router, service, repository, schemas,
models); the creation slices (`app/recipe_cards/`, later `app/bills_of_materials/`) keep writing
through its repository.

## Complexity Tracking

None.

## Stack fastapi (`api/`)

- **Contract**: `getReport` 200 (Report), 401, 403, 404, 422, 429; `downloadReportFile` 200 (`application/pdf` or `text/csv`, `Content-Disposition`), 401, 403, 404, 410, 422, 429; role Report.Reader; remove `x-planned: US-03` from both.
- **Domain slice**: `app/reports/` router, service, repository; the router included in `app/routes.py`.
- **Data**: no migration; `report.report_status_code` and `report_file` change only through the purge.
- **Upstreams**: none.
- **Tests**: unit (effective status, authz rule), `db` end to end through the API with tokens of `tests/oidc_issuer.py` (owner, other consumer, no role), purge states and idempotence, the gates.
- **Checks**: `uv run ruff check --ignore-noqa .`, `uv run ruff format --check .`, `uv run mypy`, `uv run lint-imports`, `uv run pytest`, `uv run python -m scripts.db_checks`, `uv run python -m scripts.gates all`.
