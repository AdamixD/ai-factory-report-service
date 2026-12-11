# Implementation Plan: Keep report files in Azure Blob Storage, streamed through the API

**Branch**: `feat/70-blob-report-files` | **Date**: 2026-12-11 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/070-blob-report-files/spec.md`

## Summary

Move each report's file from `report_file.file_bin` to a blob `<reportId>.<ext>` in one private
Azure Blob Storage container; the row keeps the blob's name. The worker uploads after the size check
and before it records the report available (an upload error fails the report with
`generation_failed`); the download streams the blob in chunks with the same headers; the purge deletes
the blobs of the files it deletes. The product locks `azure-storage-blob` (the opt-in of core T-74: CI
then starts Azurite) and writes its own small client in `app/core/blob.py`. A one-step migration drops
the stored files. The contract is unchanged; the production credential is T-05's.

## Technical Context

**Language/Version**: Python 3.14 (`api/.python-version`)

**Primary Dependencies**: FastAPI, SQLAlchemy 2 with pg8000 (core ADR-0055), Alembic; new: `azure-storage-blob` 12.31.1 (MIT; sync client)

**Storage**: PostgreSQL 16 (report metadata, the blob's name); Azure Blob Storage, Azurite 3.38.0 of the core-managed `api/compose.yaml` (profile `blob`) locally and in CI

**Testing**: pytest; tests marked `db` on the compose PostgreSQL (core ADR-0055) and Azurite (a throwaway container per session); contract gates (`scripts.gates`), `scripts.db_checks`

**Target Platform**: the existing container image (core US-26); nothing is deployed (E5)

**Project Type**: web service (`api/`)

**Performance Goals**: a download of 10 MB streams in chunks of 4 MiB at most (the SDK's default chunk), so the API holds at most one chunk per download (SC-005); one upload per rendered report

**Constraints**: contract 0.5.0 unchanged; no change to a core-managed file (`.factory/manifest.json`); `azure.identity` banned (GR-AUTH-006); `/ready` without the store; nothing of the file or input in logs (NFR-11)

**Scale/Scope**: two consumers; one blob per available report, at most 10 MB each, kept 7 days

## Constitution Check

- I Spec-Driven: full path (model, migration, code). Pass.
- II Living docs: `docs/data-model.md` and `docs/generated/` (af-derive-model, a model change);
  `docs/tech.md` (report files, settings, the emulator), `docs/structure.md` (`app/core/blob.py`),
  `docs/GLOSSARY.md` if "report file" names its storage; the roadmap's T-03 row `done`. Pass.
- III Stable IDs: no new FR, NFR, BR or ADR; the store is the E5 grilling's decision (Q5), recorded in
  the roadmap and the spec. Pass.
- IV Sources: none new; FR and BR through the register and the domain model. Pass.
- V Stages: T-03 of E5 at P5. Pass.
- VI One canon: `contracts/openapi.yaml` unchanged (no `contracts/` draft in this feature). Pass.
- VII Core-managed layers: `api/compose.yaml` and `.github/workflows/fastapi.yml` are used as core
  ships them; the opt-in is the lock file. Pass.
- VIII Decisions recorded: the PO's answers in the spec's Clarifications. Pass.

Post-design re-check: unchanged, pass.

## Decisions

1. **Model** (af-derive-model, a model change after P3, core ADR-0039): in `report_file`,
   `file_bin` (Binary, class personal) is replaced by `blob_name` (Name, not null, length 1..100,
   AK1 – one blob per file; definition: the blob in the report files container that holds the file's
   bytes, `<reportId>.<extension>`; class – : the name carries no business data; the file's class and
   its BR-08 rule move into the table's description and the definition). The introduction drops the
   GR-DATA-018 deviation and says where the bytes live. Regenerate `docs/generated/schema.sql`, the
   package and the diagrams.
2. **Migration 0006** (`api/migrations/versions/0006_report_file_blob.py`): `DELETE FROM report_file`
   (the PO's Q1: nothing deployed, the stored files are dropped), drop `file_bin`, add `blob_name`
   `varchar(200) NOT NULL` (the Name domain) with its AK constraint, the check of length 1..100
   and the column comment of `schema.sql` (the table comment stays the glossary's). One step, not
   expand/contract: no release runs it against data to keep (the PO's Q1). Downgrade restores
   `file_bin` on an emptied table. A Squawk rule the empty table makes moot is ignored in the
   migration with its reason.
3. **Settings** (`api/app/core/settings.py`, the product's): `blob_connection_string: SecretStr | None`
   (`BLOB_CONNECTION_STRING`), `blob_account_url: str = ""` (`BLOB_ACCOUNT_URL`), `blob_container: str
   = "report-files"` (`BLOB_CONTAINER`). A validator refuses a connection string when
   `environment == "production"` (as the local OIDC profile is refused).
4. **Client** `api/app/core/blob.py` (product's own, core T-74): `BlobStore` around the sync
   `ContainerClient`, built lazily from the settings so a missing configuration never fails startup,
   `/health`, `/ready` or gate 3; with neither setting, or with only the account URL (no credential
   until T-05), each operation raises `BlobStoreUnavailable`. Operations:
   `put(name, content)` (overwrite allowed: the name is the report's own),
   `open(name) -> Iterator[bytes] | None` (None when the blob does not exist; the first request is
   made before it returns, so a missing blob is known before the response starts),
   `delete(name)` (a missing blob is not an error, logged `report_blob_absent`), `create_container()`
   and `delete_container()` (local and tests only); every SDK error becomes a `BlobStoreError` that
   carries the SDK's error type for the log, also for a part that fails mid-download.
   `blob_store()` returns the process's store (cached per settings); the API takes it as a FastAPI
   dependency, the scripts call it directly. Errors carry no content; the SDK's HTTP logger is set to
   WARNING so no request line is logged at INFO.
5. **Worker** (`app/generation/service.py`, `app/reports/creation.py`, `app/reports/repository.py`):
   `Claimed` gains `format_code`. After rendering and the size check, before the outcome
   transaction, the worker uploads `<reportUid>.<format>`; an exception of the upload logs
   `report_file_store_error` with the exception type and sets `generation_failed`. In the outcome
   transaction: a report no longer generating, or one past its bound, gets its uploaded blob deleted
   (best effort, logged on failure); `make_available` records `ReportFile(blob_name=…)`. A failing
   commit after the upload deletes the blob and re-raises. `step(sessions, clock, *, store=None)`
   defaults to `blob_store()`, so the render worker script is unchanged; tests pass a failing store.
6. **Download** (`app/reports/service.py`, `app/reports/router.py`): `repository.file_blob_name`
   replaces `file_content`; the service opens the blob; no row → 410 as today; a missing blob → the
   state is read again at the current time: expired → 410 `report-expired`, otherwise log
   `report_file_missing` (error level, report ID only) and raise `ReportFileMissing`, which the
   problem handler answers 500 (an unexpected error, not a `DomainError`; the canon's generic
   server error, no new status in the operation). The router returns a `StreamingResponse` over the
   chunks with the media type, `Content-Disposition`, `Cache-Control: no-store` and
   `Content-Length` from `file_size_cnt`, so the headers equal today's. The parts are wrapped: a store
   that fails after the answer started logs `report_file_stream_error` (report ID, the SDK's error
   type) and breaks the connection. An available row without `file_size_cnt` is broken (BR-07): it
   logs `report_file_missing` and answers 500 like a missing blob.
7. **Purge** (`app/reports/repository.py`, `app/reports/service.py`, `scripts/purge_reports.py`):
   `repository.purge` returns the blob names of every file it deletes (the expired ones and those of
   records deleted one year later); `service.purge(session, now, store=None)` (default `blob_store()`, so the purge script is
   unchanged) deletes those blobs before the caller commits, so a store failure rolls the database back and the next run repeats it (spec edge
   case). `files_deleted` still counts them.
8. **Tests**: `api/tests/conftest.py` gains a session fixture `blob_container` (a throwaway container
   `test-<hex>` on `BLOB_CONNECTION_STRING`, failing with a hint when the emulator is not reachable,
   never skipping, like the database) and a `store` fixture; the `app` fixture overrides
   `blob_store` with it. Existing tests that read `file_bin` read the blob. New tests: upload and
   download bytes and headers, upload failure (a store that raises), missing blob → 500 and the log
   entry, purge race → 410, purge deletes blobs and tolerates a missing one, the store failing in the
   purge rolls back, settings refuse a connection string in production, the store without settings
   raises `BlobStoreUnavailable`, a 10 MB download arrives in several chunks. Gate 3
   (`tests/contract/overrides.py`) needs no store: its reports never become available.
9. **Dependency and CI**: `uv add azure-storage-blob==12.31.1` (the lock is CI's opt-in);
   `scripts/check_licenses.py` passes for MIT and its dependencies (azure-core MIT, cryptography
   Apache-2.0/BSD, isodate BSD), or `licence-exceptions.toml` names them.
10. **Docs**: `docs/tech.md` (Report files in Blob Storage: the name, the settings, the emulator
    commands, upload/download/purge, the 500 on a missing blob, T-05's credential and lifecycle
    rule); `docs/structure.md` (`app/core/blob.py`); `api/.env.example` if present gets the three
    names with placeholders; roadmap T-03 `done` in its own commit.

## Project Structure

### Documentation (this feature)

```text
specs/070-blob-report-files/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── tasks.md
├── checklists/requirements.md
└── review.md          # af-code-review rounds
```

No `contracts/` draft: the canon does not change.

### Source Code (repository root)

```text
docs/data-model.md, docs/generated/schema.sql, docs/generated/data-model/   # report_file.blob_name
docs/tech.md, docs/structure.md, docs/roadmap.md
api/pyproject.toml, api/uv.lock                 # azure-storage-blob
api/app/core/settings.py                        # BLOB_* settings
api/app/core/blob.py                            # BlobStore, blob_store()
api/app/reports/models.py                       # ReportFile.blob_name
api/app/reports/repository.py                   # Claimed.format_code, file_blob_name, purge names
api/app/reports/creation.py                     # make_available with the blob name
api/app/reports/service.py                      # download from the store, purge deletes blobs
api/app/reports/router.py                       # StreamingResponse
api/app/generation/service.py                   # upload, failure, orphan clean-up
api/migrations/versions/0006_report_file_blob.py
api/scripts/render_worker.py, api/scripts/purge_reports.py
api/tests/conftest.py and the tests named in decision 8
```

**Structure Decision**: the existing `api/` service; one new core module of the product.

## Complexity Tracking

None.

## Stack fastapi (`api/`)

- **Contract**: `GET /v1/reports/{reportId}/file` (`downloadReportFile`) keeps its statuses
  (200, 401, 403, 404, 409, 410, 422, 429) and headers; a missing blob is the generic server error.
  No canon change, no draft.
- **Domain slice**: `api/app/reports/` – router (streaming response), service (download, purge),
  repository (queries), models (`ReportFile`); `api/app/generation/service.py` (upload);
  `api/app/core/blob.py` (the client, not a domain).
- **Data**: `report_file.blob_name` replaces `file_bin` (decision 1); migration 0006 (decision 2).
- **Upstreams**: none (`contracts/upstreams.yaml` unchanged): Blob Storage is the service's own
  storage, reached through the SDK, not an HTTP upstream of `app.core.upstream`.
- **Tests**: decision 8; repository and integration tests marked `db` on PostgreSQL and Azurite.
- **Checks**: `uv run ruff check --ignore-noqa .`, `uv run mypy`, `uv run lint-imports`,
  `uv run pytest`, `uv run python -m scripts.db_checks` in `api/`.
