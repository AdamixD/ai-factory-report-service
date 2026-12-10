# Feature Specification: Keep a report's file for 7 days after it became available

**Feature Branch**: `feat/44-report-retention-7-days`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "US-07 (#44, epic E7 #43): a report's file is kept for 7 days after the report became available instead of 30 days after generation; the record still stays one year after expiry; 410 after expiry and 404 after record deletion stay (FR-24, which replaces FR-13; BR-08; CR-003; SRC-02@v2 §4.1)."

## Clarifications

### Session 2026-12-10 (feature grilling with the product owner (coordinator), PO 2026-12-10)

- Q: What happens to the reports already stored with a 30-day expiry? → A: A one-off data migration sets the expiry time of every stored report to 7 days after it became available. The migration resurrects and deletes nothing by itself: a report whose new expiry time is already past counts as expired (metadata `expired`, file 410) from then on, and the normal purge deletes its file and, a year later, its record. A test covers that case.
- Q: From which moment are the 7 days measured? → A: From the report's generation time, which is the moment the report was rendered and became available; no new attribute. The asynchronous generation of US-06 keeps that meaning (the generation time is set when rendering ends).
- Q: How does the API contract change, and is the change breaking? → A: Only descriptions: the expiry time is described as "7 days after the report became available", and the operations and responses cite FR-24 instead of FR-13; no field, type or response changes. The contract goes from 0.4.0 to 0.4.1. The change is not breaking for consumers: the shape of every answer is unchanged, SRC-02@v2 §4.1 itself announces the 7 days, and no consumer is in production yet; the pull request says so, and the product owner tells the consumers about the shorter retention in the same notice as US-06's 0.5.0.
- Q: Is the record of a failed report deleted one year after its failure (FR-24)? → A: Not in this feature: a report cannot fail yet. The failed state and the time of failure arrive with US-06, which extends the purge; this feature covers available → expired after 7 days → deleted one year later.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A new report is kept for 7 days (Priority: P1)

A consumer creates a report and downloads its file within 7 days; after that its file is gone, its metadata shows it expired and, one year later, the report is unknown.

**Why this priority**: SRC-02@v2 §4.1 shortens retention to 7 days to cut storage cost; it is the whole story.

**Independent Test**: create a report, read its metadata and its file at times before and after its expiry and one year after expiry.

**Acceptance Scenarios**:

1. **Given** a report generated at time T, **When** the consumer reads its metadata, **Then** its expiry time is exactly T + 7 days and its status is `available`.
2. **Given** a report generated at time T, **When** the consumer downloads its file just before T + 7 days, **Then** the file is served.
3. **Given** a report generated at time T, **When** the consumer reads it at T + 7 days or later, **Then** its metadata shows status `expired` and a request for its file answers 410, whether or not the purge has run.
4. **Given** a report that expired at time E, **When** the consumer reads it at E + one year or later, **Then** the service answers 404, as for an unknown report.

---

### User Story 2 - The purge applies the 7 days (Priority: P1)

The operator runs the purge; it deletes the files of reports past their 7 days, marks them expired, and deletes the records one year past expiry.

**Why this priority**: without the purge the files stay stored and the storage saving of SRC-02@v2 §4.1 is not reached.

**Independent Test**: store reports at chosen generation times, run the purge at a chosen time and inspect what remains.

**Acceptance Scenarios**:

1. **Given** a report generated 7 days or more before the run, **When** the purge runs, **Then** its file is deleted and its status is `expired`.
2. **Given** a report generated less than 7 days before the run, **When** the purge runs, **Then** it keeps its file and its status `available`.
3. **Given** a report that expired one year or more before the run, **When** the purge runs, **Then** its record is deleted.
4. **Given** a purge that already ran at a time, **When** it runs again at the same time, **Then** nothing changes.

---

### User Story 3 - Reports stored before the change follow the same rule (Priority: P2)

Reports stored with the 30-day expiry get the 7-day expiry when the service is upgraded, so one rule holds for every report.

**Why this priority**: only development and test databases hold such reports today, but two rules living side by side for 30 days would make every answer harder to reason about.

**Independent Test**: store reports with the 30-day expiry in a database at the previous schema version, upgrade it and read them.

**Acceptance Scenarios**:

1. **Given** a stored report generated 2 days ago with a 30-day expiry, **When** the service is upgraded, **Then** its expiry time is its generation time + 7 days and it stays available.
2. **Given** a stored report generated 10 days ago with a 30-day expiry, still available with its file, **When** the service is upgraded, **Then** its expiry time is its generation time + 7 days, the upgrade leaves its file and its stored status as they were, and from then on its metadata shows `expired` and its file answers 410 until the purge deletes the file.
3. **Given** a stored report already marked expired by an earlier purge, **When** the service is upgraded, **Then** it stays expired and is not resurrected; its record is deleted one year after its new expiry time.

### Edge Cases

- A request at exactly the expiry time sees the report expired (the expiry time is the first moment the file is no longer served), as today.
- A request at exactly one year after the expiry time answers 404, as today.
- Moving the expiry time of an old report earlier shortens the time before its record is deleted as well (one year after the new expiry time); no record is deleted by the upgrade itself.
- The upgrade keeps every expiry time after its generation time (7 days > 0), so the existing consistency check on stored reports holds.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST set a new report's expiry time to exactly 7 days after its generation time, the moment it became available (FR-24, BR-08).
- **FR-002**: The system MUST answer a report's metadata with status `expired` and a request for its file with 410 from its expiry time on, whether or not the purge has run (FR-24).
- **FR-003**: The system MUST answer 404 for a report from one year after its expiry time on, as for an unknown report (FR-24, FR-12).
- **FR-004**: The purge MUST delete the file and mark expired every report at or past its expiry time, delete the record of every report one year or more past its expiry time, and change nothing on a second run at the same time (FR-24).
- **FR-005**: The upgrade MUST set the expiry time of every stored report to 7 days after its generation time, and MUST NOT delete a file or a record or change a report's stored status.
- **FR-006**: The API contract MUST describe the expiry time as 7 days after the report became available and cite FR-24 where it cited FR-13, with no change to any field, type or response, at version 0.4.1.
- **FR-007**: The data model MUST state the expiry rule as 7 days after the report became available (generation time), citing FR-24 and SRC-02@v2 §4.1.

### Key Entities

- **Report**: its generation time (when it was rendered and became available) and its expiry time (7 days later); its status is available until the expiry time, then expired; its record is deleted one year after the expiry time.
- **Report file**: the stored file of a report, deleted by the purge once the report expired.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Every report created after the release expires exactly 7 days after it became available (100% of reports checked in tests).
- **SC-002**: No report file is served 7 days or more after its report became available.
- **SC-003**: After one purge run, no file of a report 7 days or more past availability remains stored.
- **SC-004**: The upgrade changes the expiry time of 100% of stored reports and deletes 0 files and 0 records by itself.
- **SC-005**: No consumer's request or answer shape changes: every existing contract test passes unchanged apart from the retention period.

## Assumptions

- Today a report exists only once it is rendered (synchronous generation), so it becomes available at its generation time; US-06 keeps generation time as the moment it became available.
- The record of a report is still kept one year after expiry (FR-24 unchanged from FR-13 in this respect); a year is 365 days, as today.
- Reads compute a report's state from the time and never depend on the purge or write (docs/tech.md, Report retention); the purge stays a command the operator runs by hand until the platform's scheduler runs it (E5).
- No new log event or metric: the purge's `reports_purged` entry with its counts stays as it is.
- Out of scope: asynchronous generation, the failed state and deleting a failed report's record (US-06, #45), scheduling the purge (E5).

## Sources *(mandatory)*

| Source | Reference | Used for |
|---|---|---|
| #44 | US-07, epic E7 #43 | scope, decisions already made, acceptance |
| FR-24 | docs/requirements/requirements.md (accepted 2026-12-10) | 7 days from availability, record one year after expiry, 410 and 404 |
| FR-03, FR-12, FR-23 | docs/requirements/requirements.md | download, access, the metadata's expiry time and status |
| CR-003 | docs/requirements/changes.md (accepted 2026-12-10, #48) | the change and the files it names for US-07 |
| SRC-02@v2 | §4.1, §4.2 | retention of 7 days |
| docs/domain-model.md | BR-08, report lifecycle | retention rule and states |
| docs/data-model.md | report.expiry_ts, report_file.file_bin | the rule to change |
| contracts/openapi.yaml | 0.4.0, getReport, downloadReportFile, Report.expiryTs | the descriptions to change |
| US-03 | specs/027-report-metadata-download/ (#31) | reads from the time, the purge, 410 and 404 |
| US-06 | #45 | what is left to it: async, failed reports |
| E7 | docs/roadmap.md (#43) | epic scope |
