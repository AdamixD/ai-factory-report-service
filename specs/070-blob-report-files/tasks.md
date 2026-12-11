---
description: "Tasks of T-03: keep report files in Azure Blob Storage, streamed through the API"
---

# Tasks: Keep report files in Azure Blob Storage, streamed through the API

**Input**: `specs/070-blob-report-files/` (spec.md, plan.md, research.md, data-model.md, quickstart.md)

**Tests**: requested by the spec (acceptance scenarios, edge cases, SC-001..SC-005); each story's tests
are listed with it. Tests marked `db` run on the compose PostgreSQL and Azurite.

## Phase 1: Setup

- [x] T001 Lock `azure-storage-blob==12.31.1` in api/pyproject.toml and api/uv.lock (`uv add`); `uv run python -m scripts.check_licenses` passes, or api/licence-exceptions.toml names what it needs (plan 9)
- [x] T002 Model change (af-derive-model): docs/data-model.md `report_file.blob_name` replaces `report_file.file_bin` as data-model.md (this feature) "report_file" says; the introduction drops the GR-DATA-018 deviation (plan 1)
- [x] T003 Regenerate docs/generated/schema.sql and docs/generated/data-model/ (`scripts/data_model_ddl.py`, `data_model_package.py`, the diagrams), each `--check` passes; look at both diagrams (plan 1)

## Phase 2: Foundational

- [x] T004 Settings `blob_connection_string` (SecretStr, refused in production), `blob_account_url`, `blob_container` in api/app/core/settings.py; test in api/tests/test_blob.py that production refuses a connection string (FR-009, plan 3)
- [x] T005 Client api/app/core/blob.py: `BlobStore` (`put`, `open`, `delete`, `create_container`), `BlobStoreUnavailable`, `blob_store()`; the SDK's HTTP logging at WARNING; tests in api/tests/test_blob.py marked `db` (put and open the same bytes, open of a missing blob is None, delete of a missing blob passes) and unmarked (no settings → `BlobStoreUnavailable` on use, never at construction; `/ready` answers 200 with no Blob settings, FR-011) (FR-009, FR-010, FR-011, plan 4)
- [x] T006 Test fixtures in api/tests/conftest.py: session `blob_container` (throwaway `test-<hex>` container on `BLOB_CONNECTION_STRING`, a hint and a failure when Azurite is not reachable), `store`, and the `app` fixture overriding `blob_store` (plan 8)
- [x] T007 Model `ReportFile.blob_name` (data-model.md (this feature) `report_file.blob_name`) in api/app/reports/models.py (plan 1)
- [x] T008 Migration api/migrations/versions/0006_report_file_blob.py: delete the stored files, drop `file_bin`, add `blob_name` with `ak1_report_file` and the comments of schema.sql; downgrade; `scripts.db_checks` passes (FR-008, plan 2)

## Phase 3: User Story 1 – the file is kept in object storage and downloaded as before (P1)

- [x] T009 [US1] `Claimed.format_code` and `file_blob_name` (replacing `file_content`) in api/app/reports/repository.py; `make_available` records `ReportFile(blob_name=…)` in api/app/reports/creation.py (FR-001, plan 5, 6)
- [x] T010 [US1] Upload in api/app/generation/service.py: after the size check, before the outcome transaction, `<reportUid>.<format>`; `step(sessions, clock, *, store=None)` defaulting to `blob_store()`, so api/scripts/render_worker.py is unchanged (FR-001, FR-002, plan 5)
- [x] T011 [US1] Download from the store in api/app/reports/service.py and a `StreamingResponse` with `Content-Length` in api/app/reports/router.py (FR-005, plan 6)
- [x] T012 [US1] Update the tests that read `file_bin` (api/tests/test_recipe_cards_api.py, test_bills_of_materials_api.py, test_reports_api.py, test_purge_reports.py, test_generation.py, test_render_worker.py, migration_rows.py and the migration tests) to the blob; test that a rendered report's blob is `<reportId>.pdf` / `.csv` with the rendered bytes, the database holds no bytes, and the download's bytes and headers equal the rendered file's; a file of about 10 MB arrives in more than one chunk (SC-001, SC-002, SC-005)

## Phase 4: User Story 2 – storage failures are visible (P2)

- [x] T013 [US2] Upload failure → `generation_failed`, `report_file_store_error` logged with the error type, input deleted, no file row; an uploaded blob of a report no longer generating or past its bound is deleted; a failing commit deletes it, in api/app/generation/service.py (FR-003, FR-004, plan 5)
- [x] T014 [US2] Missing blob → 500 problem and `report_file_missing` (error, report ID only); expired meanwhile → 410, in api/app/reports/service.py (FR-006, plan 6)
- [x] T015 [US2] Tests in api/tests/test_generation.py (a store that raises on `put`; the orphan deleted when the purge failed the report meanwhile; a file over 10 MB is never uploaded) and api/tests/test_reports_api.py (missing blob → 500 and the entry; purge race → 410) (SC-003)

## Phase 5: User Story 3 – expired files leave the storage (P3)

- [x] T016 [US3] `repository.purge` returns the blob names of the files it deletes (expired and records past one year); `service.purge(session, now, store=None)` (default `blob_store()`, so api/scripts/purge_reports.py is unchanged) deletes them before the commit (FR-007, plan 7)
- [x] T017 [US3] Tests in api/tests/test_purge_reports.py: the expired report's blob is deleted and the other kept; a missing blob is no error; a store failing in the purge leaves the database unchanged; a second run deletes nothing (SC-004)

## Phase 6: Polish

- [x] T018 docs/tech.md (report files in Blob Storage, settings, emulator commands, upload/download/purge, 500 on a missing blob, T-05's credential and lifecycle rule) and docs/structure.md (`app/core/blob.py`); api/.env.example if present (FR-012, plan 10)
- [x] T019 All checks in api/: ruff, mypy, lint-imports, pytest (with Azurite), `scripts.db_checks`, `scripts.gates all --base origin/develop`; no file of .factory/manifest.json changed (SC-006); quickstart.md by hand
- [x] T020 docs/roadmap.md: T-03 `done` with its pull request, in its own commit

## Dependencies

- T001 before T005; T002 → T003 → T007 → T008.
- Phase 2 before the stories. US1 (T009–T012) before US2 (T013–T015, which extend the same functions);
  US3 (T016–T017) depends only on Phase 2 and T009.
- T018–T020 last.

## Parallel opportunities

- T002–T003 (docs) and T004–T006 (client) in parallel.
- T016–T017 (purge) in parallel with T013–T015 once T009 is done.

## Implementation strategy

MVP is US1: files go to the store and come back unchanged. US2 makes its failures visible; US3 keeps
retention. One pull request for all three (the task is one roadmap item).
