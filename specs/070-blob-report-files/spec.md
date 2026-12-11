# Feature Specification: Keep report files in Azure Blob Storage, streamed through the API

**Feature Branch**: `feat/70-blob-report-files`

**Created**: 2026-12-11

**Status**: Draft

**Input**: User description: "Issue #70 (Task T-03 under epic E5 #57), branch feat/70-blob-report-files: keep each report's file in a private Azure Blob Storage container instead of the database row (the GR-DATA-018 deviation of docs/data-model.md ends), streamed to the consumer through the API; the contract unchanged; built and tested against the Azurite emulator that core T-74 (ai-factory-core v0.4.1) added to api/compose.yaml and CI; the production credential (managed identity) and the Azure resources belong to T-05."

## Clarifications

### Session 2026-12-11 (feature grilling with the product owner (coordinator); PO 2026-12-11: yes to all four recommendations and to the move of the managed identity)

- Q: What happens to report files already in PostgreSQL when the migration runs? → A: One-step migration: the file's bytes in the database are replaced by the name of its blob, and the files stored so far are dropped; their reports then answer a download with 410 like an expired file. No release of the service has been deployed, so there is no data to keep, and a two-release expand/contract would add a follow-up item for nothing.
- Q: What if storing the file in Blob Storage fails when the worker finishes rendering? → A: The report is set failed with `generation_failed` (FR-25) and the type of the error is logged; there is no retry, as for any other rendering error (US-06 Q3).
- Q: What does a download answer when the report is available by its times but its blob is missing (lost, or deleted early by a misconfigured lifecycle rule)? → A: 500 with a problem document, and an error log entry `report_file_missing` for operations. A report that expired in the meantime (a race with the purge) still answers 410 `report-expired`.
- Q: How is a blob named? → A: The report's public ID and the file extension (`<reportId>.<ext>`, for example `3f2c….pdf`), flat in one container; never the report's file name, which carries formula codes.
- Q: Who wires the production credential? → A: T-05, with the Blob Storage account, the private container and its lifecycle rule; core US-31 decides the credential (managed identity), and until then the identity SDK stays banned (GR-AUTH-006). This feature reads the account URL setting but connects with a connection string only outside production.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A rendered report's file is kept in object storage and downloaded as before (Priority: P1)

A consumer (formula-maker, blade-maker) creates a report; the worker renders it and stores its file in the service's private Blob Storage container under the report's ID. When the consumer downloads the file, the service streams it from the container: the consumer receives the same bytes, media type, file name and caching headers as before. The database keeps only which blob holds the file.

**Why this priority**: It is the task itself: files up to 10 MB in database rows are a deviation from GR-DATA-018 that was to end with the platform (E5 grilling Q5), and the contract must not change for the consumers.

**Independent Test**: With the emulator running, create a recipe card and a bill of materials, let the worker render them, download each file; compare the bytes and headers with what the renderer produced, and see that the container holds `<reportId>.pdf` and `<reportId>.csv` while the database holds no file bytes.

**Acceptance Scenarios**:

1. **Given** a queued recipe card, **When** the worker renders it, **Then** the container holds the PDF under `<reportId>.pdf`, the report becomes available with its file size, and the database stores the blob's name, not the bytes.
2. **Given** an available report, **When** its consumer downloads the file, **Then** the answer is 200 with the stored bytes, the report type's media type, `Content-Disposition: attachment` with the report's file name and `Cache-Control: no-store`, exactly as before this change.
3. **Given** an available bill of materials, **When** its consumer downloads it, **Then** the CSV arrives the same way under `text/csv`.
4. **Given** a file near the 10 MB limit, **When** it is downloaded, **Then** the service sends it in parts without holding the whole file in memory at once.

---

### User Story 2 - Failures around the storage are visible and never silent (Priority: P2)

When the file cannot be stored, the consumer learns at once that the report failed; when an available report's blob has gone missing, the consumer gets a server error rather than a false "expired", and operations get an error log entry.

**Why this priority**: The storage is a second system next to the database; its failures must keep FR-25's promise (a failed report with a reason) and must not hide data loss.

**Independent Test**: Make the store refuse the upload, run the worker: the report is failed with `generation_failed`. Delete an available report's blob and download it: 500 with a problem document and one `report_file_missing` entry; the report's metadata still reads available.

**Acceptance Scenarios**:

1. **Given** a generating report and a store that refuses the upload, **When** the worker finishes rendering, **Then** the report is failed with `generation_failed`, its input is deleted, no file is recorded, the error's type is logged and nothing is retried.
2. **Given** an available report whose blob is missing, **When** its consumer downloads the file, **Then** the service answers 500 with a problem document and writes one error entry `report_file_missing` with the report's ID only.
3. **Given** a report that expires between the read of its row and the fetch of its blob (the purge deleted both), **When** its consumer downloads the file, **Then** the service answers 410 `report-expired`.
4. **Given** a file over 10 MB, **When** the worker renders it, **Then** the report is failed with `file_too_large` and nothing is uploaded (BR-13, as today).

---

### User Story 3 - Expired files leave the storage (Priority: P3)

The purge deletes the blob of every report whose 7 days have passed, together with its file record, so the storage keeps no file past its retention (FR-24, BR-08).

**Why this priority**: Retention is a requirement; the lifecycle rule of T-05 is only a safety net behind it.

**Independent Test**: Store an available report whose expiry has passed and one that has not; run the purge; the expired one's blob and file record are gone and the report reads expired, the other's blob stays; a second run deletes nothing.

**Acceptance Scenarios**:

1. **Given** an expired report with its blob, **When** the purge runs, **Then** its blob and its file record are deleted, the report is marked expired, and the purge's log entry counts the deleted files.
2. **Given** a report whose blob is already gone, **When** the purge removes its file record, **Then** the purge does not fail.
3. **Given** a report deleted one year after expiry, **When** the purge removes its record, **Then** no blob of it remains.
4. **Given** nothing to delete, **When** the purge runs again, **Then** it deletes nothing and reports zero.

### Edge Cases

- The worker uploads the file, then finds the report no longer generating (the purge failed it with a timeout meanwhile): the uploaded blob is deleted again, and the report keeps its failed state.
- The transaction that records an available report fails after the upload: the blob is deleted again (best effort); a blob left behind holds no reference and the lifecycle rule (T-05) removes it.
- The blob store cannot be reached during a download: the answer is a 500 problem, as for an unreachable database; the report's metadata (getReport) does not need the store and keeps working.
- The store cannot be reached during the purge: the purge fails and changes nothing in the database, so the next run deletes the same files.
- Readiness (`/ready`) checks the database only; an outage of the store never takes the replicas out of service.
- The migration runs on a database that holds files: they are dropped, and their reports answer a download with 410 until their records age out.
- A blob name never carries the report's file name, the consumer or any input.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The worker MUST store a rendered file in the private container under the name `<reportId>.<extension>` before it records the report available, and the database MUST keep the blob's name in place of the file's bytes.
- **FR-002**: The size check of BR-13 MUST stay before the upload: a file over 10 MB is never uploaded and the report fails with `file_too_large`.
- **FR-003**: When the upload fails, the report MUST become failed with `generation_failed`, its input MUST be deleted and the error's type (never its message) MUST be logged; there is no retry.
- **FR-004**: A blob uploaded for a report that the worker then cannot record available MUST be deleted again.
- **FR-005**: Downloading an available report's file MUST return the stored bytes with the same status, media type and headers as before, sent in parts from the store.
- **FR-006**: When an available report's blob is missing, the download MUST answer 500 with a problem document and log one error entry `report_file_missing` with the report's ID only; when the report expired meanwhile, it MUST answer 410 `report-expired`.
- **FR-007**: The purge MUST delete the blob of every file it deletes (at expiry and with records deleted one year later); a blob already missing is not an error; it stays idempotent.
- **FR-008**: The migration MUST replace the file's bytes by the blob's name in one step and drop the files stored so far.
- **FR-009**: The connection settings MUST come from the environment: a container name, an account URL for production, and a connection string as a secret, used only outside production (refused in production, like a local identity profile).
- **FR-010**: No log entry, blob name or metadata MUST carry the file's content, its file name or the report's input (NFR-11).
- **FR-011**: The readiness probe MUST NOT depend on the store.
- **FR-012**: `docs/data-model.md`, the generated model, `docs/tech.md` and `docs/structure.md` MUST describe the storage, and the GR-DATA-018 deviation MUST be removed from the data model.

### Key Entities

- **Report file**: the rendered PDF or CSV of a report, kept until the report expires; its bytes now live in the private container as one blob named after the report, and the record keeps the blob's name.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Every file downloaded after this change is byte-identical to the rendered file, with the same headers as before; the API contract is unchanged and its gates pass.
- **SC-002**: After the change the database holds no file bytes; every available report has exactly one blob.
- **SC-003**: A failed upload is visible to the consumer within the same worker step as a failed report with `generation_failed`, not after the 120-second time bound.
- **SC-004**: After the purge runs, no blob of an expired report remains.
- **SC-005**: Downloading a 10 MB file does not hold the whole file in the API's memory at once.
- **SC-006**: Files managed by ai-factory-core are unchanged, and no cloud resource is created.

## Assumptions

- The Azurite emulator of the core-managed `api/compose.yaml` (profile `blob`) stands in for Azure Blob Storage locally and in CI; CI starts it once the lock file holds the Blob SDK (core T-74).
- The container is created by the platform (T-05) in production; locally and in tests it is created by a command or the test fixture, never by a request.
- The production credential, the account, the container and its lifecycle rule are T-05's (with core US-31); until then the service runs with a connection string only outside production.
- BR-13 (10 MB) stays the business limit; the store's own limits are far higher.
- Out of scope: deployment, Azure resources, the identity SDK, a content delivery network or direct downloads from the store (signed URLs).

## Sources *(mandatory)*

**Jira**: –

| Source | Reference | Used for |
|---|---|---|
| #70 | T-03, epic E5 #57 | scope |
| E5 grilling | #56, recorded in #60, Q5 (2026-12-10) | Azure Blob Storage, private container, streamed through the API, contract unchanged, lifecycle rule as a safety net, BR-13 stays |
| FR-03, FR-24, FR-25, FR-27 | docs/requirements/requirements.md | download, retention with 410, failed reports, 409 before available |
| NFR-11, NFR-12, NFR-13 | docs/requirements/requirements.md | nothing of the file or input in logs; trace IDs; the end entry of a report |
| BR-08, BR-13 | docs/domain-model.md | retention of the file; 10 MB limit |
| GR-DATA-018 | docs/data-model.md (introduction) | the deviation this task ends |
| ADR-0002 | docs/adr/ | the worker that renders and records the outcome |
| core T-74 | ai-factory-core v0.4.1, synced in #69; .claude/skills/af-fastapi/SKILL.md "Files in Azure Blob Storage"; api/compose.yaml | the emulator, the opt-in and the setting names |
| GR-AUTH-006 | .factory/policies.md | the identity SDK stays banned until core US-31 |
| T-05 | docs/roadmap.md | the production credential, the account, the container and its lifecycle rule |
| PO grilling | round 1 of T-03, 2026-12-11 (coordinator) | the Clarifications |
