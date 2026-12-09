# Feature Specification: Read a report's metadata and download its file until it expires

**Feature Branch**: `feat/27-report-metadata-download`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "US-03 (#27, epic E3 #16): a consumer with the role Report.Reader reads the metadata of one of its reports and downloads its file until the report expires; after expiry the metadata shows it as expired and the file answers 410; another consumer's or an unknown report answers 404. Folds in #26 (deferred review findings of #17)."

## Clarifications

### Session 2026-12-09 (feature grilling with the product owner; the maintainer's decision: "Tak, Q1–Q4 A, kolejność bez zmian")

- Q: How is expiry applied? → A: A read computes the report's state from the time: a report past its expiry time reads as expired and its file answers 410, and a report more than one year past its expiry answers 404, whether or not the purge has run. An idempotent purge command (`python -m scripts.purge_reports`) marks expired reports, deletes their files and deletes the records one year after expiry; the platform's scheduler runs it from E5 (the platform is not chosen yet).
- Q: Which cache headers? → A: `Cache-Control: no-store` on both operations: the file and the metadata are business secrets.
- Q: What do reads log and count? → A: One JSON log entry per read with metadata only (the report ID and the outcome 200, 404 or 410), never contents; no new metric (NFR-07 counts created reports and errors).
- Q: Does #26 go into this branch? → A: Yes: ADR-0001's More Information records the maintainer's acceptance (2026-12-09), the comments at `api/app/rendering/pdf.py:1` and `api/pyproject.toml:23` stop calling ADR-0001 proposed, and the pull request closes #26.
- Q: Under which name and media type is the file downloaded? → A: `Content-Disposition: attachment; filename="<fileName>"` with the report's stored file name (already limited to `[A-Za-z0-9._-]` by US-02), and the media type of its format: `application/pdf` for pdf, `text/csv` for csv.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The creator downloads its report (Priority: P1)

formula-maker created a recipe card (US-02) and follows its `Location` to read the report's
metadata, then downloads the PDF under its file name.

**Why this priority**: without the download a created report is of no use to its consumer (FR-03).

**Independent Test**: create a recipe card with a token of formula-maker, then read its metadata and download its file with a token that has Report.Reader for the same consumer.

**Acceptance Scenarios**:

1. **Given** an available report of the caller and a token with Report.Reader, **When** its metadata is requested, **Then** the answer is 200 with the same fields the creation returned (`reportTypeCode`, `formatCode`, `templateVersionNum`, `reportStatusCode` available, `generationTs`, `expiryTs`, `pageCnt`, `fileName`) and `Cache-Control: no-store`.
2. **Given** that report, **When** its file is requested, **Then** the answer is 200 with the stored bytes, the media type of its format, `Content-Disposition: attachment; filename="<fileName>"` and `Cache-Control: no-store`.

---

### User Story 2 - A consumer sees only its own reports (Priority: P1)

**Why this priority**: the files are business secrets of each consumer (FR-12, NFR-05).

**Independent Test**: request another consumer's report and an unknown ID with a token that has Report.Reader.

**Acceptance Scenarios**:

1. **Given** a report of another consumer, **When** its metadata or file is requested, **Then** the answer is 404, the same problem as for an unknown report.
2. **Given** an ID no report has, **When** its metadata or file is requested, **Then** the answer is 404.
3. **Given** a request without a token or with an invalid one, **Then** 401; **given** a token without Report.Reader (for example only RecipeCard.Writer), **Then** 403.

---

### User Story 3 - Expired reports keep their metadata, not their file (Priority: P2)

**Why this priority**: retention is a promise to the consumers (FR-13, BR-08) and limits what the service keeps.

**Independent Test**: move a report's expiry into the past and read it before and after the purge; move it more than one year into the past and read it again.

**Acceptance Scenarios**:

1. **Given** a report whose expiry time has passed, **When** its metadata is requested, **Then** the answer is 200 with `reportStatusCode` expired, before and after the purge.
2. **Given** that report, **When** its file is requested, **Then** the answer is 410, before and after the purge.
3. **Given** a report that expired more than one year ago, **When** its metadata or file is requested, **Then** the answer is 404, before and after the purge.
4. **Given** reports in each of these states, **When** the purge runs, **Then** available reports are unchanged, every report past its expiry is marked expired and has no file, every report more than one year past its expiry is deleted, and a second run changes nothing.

---

### User Story 4 - The request limit holds on reads (Priority: P3)

**Acceptance Scenarios**:

1. **Given** a consumer that sends more than 20 requests in one second, **Then** the excess is refused with 429 and `Retry-After` (NFR-02), on both operations.

### Edge Cases

- A report ID that is not a UUID: 422 with a problem whose `errors[]` names `reportId`; the canon declares it (`InvalidReportId`), since the framework validates the path parameter before any lookup. Nothing is read.
- Expiry exactly now: a report is expired from its expiry time on (`expiryTs` ≤ now).
- A report marked available whose expiry has passed (the purge has not run): it reads as expired and its file answers 410.
- The purge runs while a download is in progress: the download that already read the file completes; the next request answers 410.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST return a report's metadata to its owner with the role Report.Reader (FR-04, FR-19).
- **FR-002**: The system MUST return a report's file to its owner with the role Report.Reader while the report is available, with the media type of its format and the stored file name as an attachment (FR-03).
- **FR-003**: The system MUST answer 404 for an unknown report, another consumer's report and a report more than one year past its expiry, with the same problem in each case (FR-12, FR-13).
- **FR-004**: The system MUST show a report past its expiry time as expired and answer 410 for its file, whether or not the purge has run (FR-13).
- **FR-005**: The purge MUST mark every report past its expiry as expired and delete its file, delete every report more than one year past its expiry, leave available reports unchanged, and change nothing on a second run (FR-13, BR-08).
- **FR-006**: Both operations MUST answer with `Cache-Control: no-store`.
- **FR-007**: Each read MUST write one log entry with the report ID and the outcome only, never the file or the metadata values beyond the ID (NFR-05, NFR-06).
- **FR-008**: Both operations MUST be built without `x-planned` in `contracts/openapi.yaml` (core T-29).
- **FR-009**: ADR-0001 MUST record the maintainer's acceptance (2026-12-09) in its More Information, and no comment in `api/` calls ADR-0001 proposed (#26).

### Key Entities

- **Report**: one generated document of a consumer; its metadata and its lifecycle available → expired → deleted (docs/domain-model.md).
- **Report file**: the stored PDF or CSV bytes of a report, kept until the report expires.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A consumer downloads the same bytes the service stored for its report, under the file name the creation returned.
- **SC-002**: No request of one consumer reveals whether a report of another consumer exists: every such request gets the same answer as an unknown report.
- **SC-003**: After expiry, 100 % of file requests are refused with 410 and 0 report files past their expiry remain after the purge.
- **SC-004**: The contract gates and the database checks pass with both operations built and no `x-planned` marker on them.

## Assumptions

- Reading metadata and downloading are the same role, Report.Reader; a Writer role alone does not read (FR-19, decided in US-02).
- The purge is a command the platform's scheduler runs (E5); until then it runs by hand or in tests. Report files stay in PostgreSQL (BR-13) until object storage arrives with the platform (E5).
- The bill of materials (US-04) uses the same operations; this story tests them with recipe cards and with a CSV report row written directly in the tests.
- The optional recipe card fields (US-05, CR-002) do not affect these operations.

## Sources *(mandatory)*

| Source | Reference | Used for |
|---|---|---|
| #27 | US-03, epic E3 #16 | scope |
| #26 | Deferred review findings of #17 (round 4) | ADR-0001 acceptance note and stale comments |
| contracts/openapi.yaml | 0.1.1, getReport, downloadReportFile | operations, statuses, role, headers |
| docs/data-model.md | report, report_file, Report Status | stored state |
| docs/domain-model.md | BR-08, report lifecycle | retention |
| FR-03, FR-04, FR-12, FR-13, FR-18, FR-19, NFR-02, NFR-05, NFR-06, NFR-07 | docs/requirements/requirements.md | behaviour and limits |
| ADR-0001 | docs/adr/ (accepted 2026-12-09) | report files in PostgreSQL, the acceptance note |
| US-02 | specs/017-recipe-card-pdf/ (#23) | the reports it creates, the file name rule |
