# Feature Specification: Accept reports with 202 and render them asynchronously

**Feature Branch**: `feat/45-async-report-generation`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "US-06 (#45, epic E7 #43): creating a recipe card or a bill of materials answers 202 with the report's ID in state queued; a separate worker renders it asynchronously; the consumer reads its state (queued, generating, available, failed, expired) and downloads the file once available; a report still queued or generating 120 s after acceptance fails with generation-timeout; the stored input is deleted when the report leaves queued/generating, never logged or returned; a file requested before availability answers 409 report-not-ready or report-failed; failed records are deleted one year after failure (FR-21, FR-22, FR-23, FR-24, FR-25, FR-27, NFR-09..NFR-13, CR-003)."

## Clarifications

### Session 2026-12-10 (feature grilling with the product owner (coordinator), PO 2026-12-10)

- Q: How long may a report stay queued or generating (the time bound of FR-25 and BR-15)? → A: 120 s from its acceptance: four times NFR-09's 30 s target, room for a queue spike and a worker's graceful shutdown. A report still queued or generating then fails with the error code `generation_timeout`.
- Q: Which error codes can a failed report carry? → A: Three: `generation_timeout` (the bound passed), `file_too_large` (the rendered file is over 10 MB, BR-13) and `generation_failed` (any other rendering error, without details); they are values of a closed list of the data model, so they are written in lower snake case like the report's other codes (GR-DATA-008; PO informed 2026-12-10), while the problem codes of the 409 below stay kebab-case. The file size is known only after rendering, so a too-large file no longer answers the create request with 422: the report is accepted and ends failed. This is a behaviour change for consumers and the consumer notice names it.
- Q: Is a failed rendering retried? → A: No. Rendering is deterministic, a failure is final and the consumer submits again. A worker that stops gracefully finishes its current report first; a report whose worker crashed stays generating until the bound fails it with `generation_timeout`.
- Q: What does downloading a file before it is available answer (FR-27)? → A: 409 with the code `report-not-ready` and a `Retry-After: 2` header for a queued or generating report, 409 with `report-failed` without the header for a failed one; neither carries any input. The kebab-case codes follow the API's existing codes (`report-not-found`, `report-expired`) and replace the upper-case names of the CR-003 discussion.
- Q: When is the record of a failed report deleted (FR-24)? → A: One year after it failed. The service records the failure time internally; the API does not show it (FR-23 unchanged).
- Q: What is a report's generation time once rendering is asynchronous? → A: The moment rendering starts, the time printed on the file, as today; the report becomes available a few seconds later, when its file is stored. The product owner noted that the 7 days may run from the generation time, the same for a consumer; review round 1 (R1-2) found that the accepted FR-24 and BR-08 run them from availability, so the expiry time is 7 days after the file was stored, a few seconds after the generation time + 7 days (product owner informed 2026-12-10).
- Q: Which asynchronous mechanism? → A: The service's own PostgreSQL holds the queue (the queued report is the job) and a separate worker process from the same image renders the reports, so rendering never slows acceptance. The worker must start locally, in CI and in the image without changing a file managed by ai-factory-core; if it cannot, that is a core request. The decision is ADR-0002, `proposed` for the maintainer.
- Q: Is the queue capped when it grows? → A: No. Within the request limit (NFR-02) every valid request is accepted with 202; an overload shows in the queue-time metric and in timeouts.
- Q: What does a consumer see when no worker runs? → A: Reads compute the timeout from the time, as they compute expiry: a report past its bound reads as failed with `generation_timeout` even before the service records it. The worker records timeouts as it polls and the purge does too; both delete the input.
- Q: What does a report show from acceptance on? → A: Its ID, report type, format, template version (current at acceptance, BR-05), acceptance time, state and file name; its generation time, expiry time and page count (PDF) once rendered; its error code once failed. Both create operations answer 202 with this report and a `Location` header naming it.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A report is accepted at once and rendered in the background (Priority: P1)

A consumer (formula-maker, blade-maker) submits a valid recipe card or bill of materials. The service checks the input as today and answers at once with 202 and the new report, queued. The consumer polls the report until it is available and then downloads its file, which looks exactly as a synchronously rendered file did.

**Why this priority**: It is the change itself (SRC-02@v2 §1.1, §1.2): acceptance no longer waits for rendering.

**Independent Test**: Submit a valid recipe card, see 202 with state queued and a Location; run the worker; read the report (available, with generation time, expiry time and page count) and download the PDF.

**Acceptance Scenarios**:

1. **Given** a consumer with the role RecipeCard.Writer and a valid recipe card input, **When** it submits the input, **Then** the service answers 202 with a report in state `queued`, its acceptance time, template version, file name and a `Location` header, and no generation time, expiry time or page count.
2. **Given** the same for a bill of materials with BillOfMaterials.Writer, **When** it submits the input, **Then** the same holds with format csv.
3. **Given** a queued report, **When** the worker renders it, **Then** the report reads `available` with its generation time (the time printed on the file), an expiry time 7 days after it became available and, for a PDF, its page count, and its file downloads as before.
4. **Given** an invalid input, a body over 1 MB, a missing role or too many requests, **When** the consumer submits it, **Then** the service answers 422, 413, 401/403 or 429 exactly as today and creates no report.
5. **Given** a report being rendered, **When** the consumer reads it, **Then** it reads `generating`.

---

### User Story 2 - A report that cannot be rendered ends failed with a reason (Priority: P1)

A report whose rendering fails, whose file is too large, or which is still not rendered 120 s after its acceptance ends failed with an error code. Its input is deleted and no file is created.

**Why this priority**: Without it a consumer could wait forever (FR-25, BR-15) and the input could stay stored (NFR-11).

**Independent Test**: Make rendering fail, make a file too large and let a report pass its bound; read each report and see `failed` with its error code; check that no input and no file remain.

**Acceptance Scenarios**:

1. **Given** a queued report whose rendering raises an error, **When** the worker processes it, **Then** it reads `failed` with `generation_failed`, its input is deleted and it has no file.
2. **Given** a queued report whose rendered file is larger than 10 MB, **When** the worker processes it, **Then** it reads `failed` with `file_too_large`, its input is deleted and nothing of the file is stored.
3. **Given** a report accepted more than 120 s ago and still queued or generating, **When** the consumer reads it, **Then** it reads `failed` with `generation_timeout`, whether or not a worker or the purge has recorded it yet.
4. **Given** such a report, **When** the worker polls or the purge runs, **Then** the report is stored as failed with `generation_timeout` and its input is deleted.
5. **Given** a failed report, **When** one year has passed since it failed and the purge runs, **Then** its record is deleted and a read answers 404.

---

### User Story 3 - A file asked for too early answers 409 without the input (Priority: P2)

A consumer that asks for the file of a report that is not yet available learns why, and nothing of what it sent comes back.

**Why this priority**: FR-27; a consumer must tell "wait" from "give up" without guessing.

**Independent Test**: Download the file of a queued, a generating and a failed report.

**Acceptance Scenarios**:

1. **Given** a queued or generating report, **When** its consumer downloads the file, **Then** the service answers 409 with code `report-not-ready` and `Retry-After: 2`.
2. **Given** a failed report, **When** its consumer downloads the file, **Then** the service answers 409 with code `report-failed` and no Retry-After.
3. **Given** either case, **When** the answer is inspected, **Then** it contains none of the report's input.
4. **Given** another consumer's report in any state, **When** a consumer reads it or its file, **Then** the service answers 404 as today.

---

### User Story 4 - Operators can follow asynchronous work (Priority: P2)

An operator follows a report from its acceptance to its end by the trace ID of the accepting request, and sees how long reports wait and render.

**Why this priority**: NFR-12 and NFR-13 (SRC-02@v2 §5.1, §5.2).

**Independent Test**: Accept a report with a traceparent header, run the worker and check that every log entry about its rendering carries that trace ID and the queue time, generation time, report type and consumer.

**Acceptance Scenarios**:

1. **Given** a report accepted with a traceparent, **When** the worker renders it, **Then** each log entry about it carries the trace ID of the accepting request.
2. **Given** a report that ends available or failed, **When** it ends, **Then** one log entry records its report type, consumer, outcome, error code if any, time in the queue and generation time, and none of its input.

### Edge Cases

- Two workers poll at once: each report is rendered by exactly one of them.
- A worker crashes while rendering: the report stays generating until its bound, then fails with `generation_timeout`; its input is deleted then.
- A worker is asked to stop: it takes no new report and finishes the one it renders.
- A report is rendered just as its bound passes: the outcome recorded first wins; a report already failed is never made available afterwards, and the other way round.
- The template version changes between acceptance and rendering: the report is rendered with the version recorded at acceptance (BR-05).
- The rendering crashes after the database lost the connection: the report stays generating until its bound.
- Reports stored before this change (available or expired) keep their values; their acceptance time is their generation time.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Creating a recipe card or a bill of materials MUST validate the input synchronously exactly as today and, for a valid input, store the report in state `queued` with its acceptance time, template version current at acceptance and file name, store its input, and answer 202 with the report and a `Location` header (FR-21, FR-22, BR-05, BR-14).
- **FR-002**: A worker MUST take queued reports one at a time, oldest acceptance first, set each to `generating`, render it with its recorded template version and store its file, generation time, expiry time (7 days after the file is stored) and page count, set it `available` and delete its input, in one step that either completes or changes nothing (FR-21, FR-22, BR-07).
- **FR-003**: If rendering fails, the worker MUST set the report `failed` with `generation_failed`; if the file is over 10 MB, with `file_too_large`; in both cases record the failure time, delete the input and store no file (FR-25, BR-13).
- **FR-004**: A report still queued or generating 120 s after its acceptance MUST read as `failed` with `generation_timeout`; the worker and the purge MUST record it as such with its failure time and delete its input (FR-25, BR-15).
- **FR-005**: Reading a report MUST return its state among queued, generating, available, failed and expired, and the fields of the Clarifications for that state (FR-23).
- **FR-006**: Downloading the file of a queued or generating report MUST answer 409 `report-not-ready` with `Retry-After: 2`; of a failed report, 409 `report-failed`; neither answer contains input (FR-27).
- **FR-007**: The purge MUST delete the record of a failed report one year after its failure time, as it deletes an expired one one year after expiry (FR-24, BR-08).
- **FR-008**: The input MUST be stored only while its report is queued or generating, MUST never be logged or returned, and MUST be deleted in the same step that moves the report out of those states (NFR-11, BR-09).
- **FR-009**: Every log entry about rendering a report MUST carry the trace ID of the request that accepted it (NFR-12).
- **FR-010**: When a report ends available or failed, the service MUST log one entry with its report type, consumer, outcome, error code, time in the queue and generation time (NFR-13); for a report that timed out while generating, whose rendering start is not stored, the time in the queue and the generation time are unknown and logged as null.
- **FR-011**: A worker MUST stop gracefully on a termination signal: it takes no new report and finishes the current one.
- **FR-012**: The worker MUST run from the same image and code as the API, started locally, in CI tests and in the image without changing a file managed by ai-factory-core.
- **FR-013**: The API contract `contracts/openapi.yaml` MUST describe 202 for both create operations, the report's new states, acceptance time and error code, the nullable rendering fields and the 409 of downloadReportFile, as version 0.5.0, a breaking change.

### Key Entities

- **Report**: now exists from acceptance; gains its acceptance time, an error code and an internal failure time; its generation time, expiry time and file size are unknown until it is rendered.
- **Report input**: the consumer's validated input and the trace ID of the accepting request, kept only while the report is queued or generating; a business secret that may hold personal data (the approver's name).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 95% of create requests are answered in under 300 ms within the request limits, rendering included or not (NFR-10).
- **SC-002**: 95% of reports of up to 50 pages are available within 30 s of their acceptance with one worker running and requests within the limits (NFR-09).
- **SC-003**: No report stays queued or generating in a read more than 120 s after its acceptance.
- **SC-004**: After a report leaves queued or generating, 0 bytes of its input remain stored, and no log entry or answer ever contains input.
- **SC-005**: Every log entry about a report's rendering carries the trace ID of its accepting request.
- **SC-006**: With two workers running, each accepted report is rendered exactly once.

## Assumptions

- The template version is fixed at acceptance; a superseded template version still renders (the version folders stay, BR-05).
- The worker is a command of the existing service, run as its own process next to the API; the platform runs it from E5, until then it is started by hand, as the purge is.
- The worker polls the queue about once a second when idle; a few seconds of queue time count toward NFR-09's 30 s.
- Metrics are structured log entries, as today; an export to a metrics system comes with the platform (E5).
- Reports stored before the change are available or expired; the migration sets their acceptance time to their generation time and changes nothing else.
- Out of scope: the completion webhook (FR-26, E8), scheduling the worker and the purge (E5), retrying a failed rendering.

## Sources *(mandatory)*

| Source | Reference | Used for |
|---|---|---|
| #45 | US-06, epic E7 #43 | scope, decisions already made, acceptance |
| FR-21, FR-22, FR-23, FR-24, FR-25, FR-27 | docs/requirements/requirements.md (accepted 2026-12-10) | 202 and asynchronous rendering, states, failure and bound, 409, failed record retention |
| NFR-09, NFR-10, NFR-11, NFR-12, NFR-13 | docs/requirements/requirements.md (accepted 2026-12-10) | generation and acceptance times, transient input, trace ID, queue-time metric |
| NFR-02, NFR-03 | docs/requirements/requirements.md | request limit and body limit kept |
| CR-003 | docs/requirements/changes.md (accepted 2026-12-10, #48) | the change and the files it names for US-06 |
| SRC-02@v2 | §1.1, §1.2, §1.3, §3.3, §4.1, §5.1, §5.2 | asynchronous generation, times, confidentiality, retention, logs and metrics |
| docs/domain-model.md | BR-05, BR-07, BR-08, BR-09, BR-13, BR-14, BR-15, report lifecycle | rules and states |
| ADR-0001 | docs/adr/ | the PDF engine, which stands |
| contracts/openapi.yaml | 0.4.1, changed to 0.5.0 by this feature | createRecipeCard, createBillOfMaterials, getReport, downloadReportFile, Report |
| US-07 | specs/044-report-retention-7-days/ (#44, #50) | retention from the generation time, reads from the time, the purge |
| E7 | docs/roadmap.md (#43) | epic scope |
| PO grilling | round 1 of US-06, 2026-12-10 (coordinator) | the Clarifications |
