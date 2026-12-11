# Data model – report-service

The logical relational model of what report-service stores: the reports it accepted, their inputs
while they wait to be rendered, their files until they expire, and the consumers that requested
them. Derived from `docs/domain-model.md`, the register (FR-03..FR-20 with CR-001 and CR-002;
asynchronous generation and retention, FR-21..FR-27, under CR-003) and SRC-01@v1, SRC-02@v2,
SRC-05@v1 and SRC-06@v1. The input of a report (a formula, a configuration) is kept only while the
report is queued or generating (BR-09, NFR-11); the consistency checks of the inputs (BR-10, BR-11)
and the rendering-only rule (BR-12) apply to requests, not to stored data, and their cases are the
invariant vectors in `tests/vectors/`. A report file's bytes, up to 10 MB (BR-13), live outside the database as one blob in a
private Azure Blob Storage container, deleted with its `report_file` row when the report expires
(BR-08); the row keeps the blob's name and carries the class of its content (T-03). Migration 0006
dropped the files stored in the database before T-03, so a report stored before it may read
available without a file, a departure from BR-07 limited to databases that held reports then
(nothing was deployed; the product owner's T-03 Q1). The request
limit's counts (NFR-02) are shared by every API replica in `request_cnt`, which the migration
creates unlogged: a database crash only resets the counts of the current second (ADR-0003); the
convention has no marker for that, so the generated DDL shows a plain table. Terms:
`docs/GLOSSARY.md`.

![Logical ER diagram](generated/data-model/Report%20Service_logical.svg)
![Physical ER diagram](generated/data-model/Report%20Service_physical.svg)

## Relationships

| Parent | Child | Foreign key | Type | Phrase (parent → child) | Phrase (child → parent) | Cardinality (parents per child : children per parent) | On delete |
|---|---|---|---|---|---|---|---|
| consumer | report | consumer_key | non-identifying | requests | is requested by | 1 : 0..n | restrict |
| report | report_file | report_key | identifying | is stored as | stores | 1 : 0..1 | cascade |
| report | report_input | report_key | identifying | is rendered from | is rendered into | 1 : 0..1 | cascade |

## consumer
**Consumer** – A product that requests reports from the service through its API.
Concept: consumer · System of record: identity provider
Kind: master · Subject areas: Consumers

| Column | Domain | Null | Key | Validation rule | Constraint | Class | Definition | Origin |
|---|---|---|---|---|---|---|---|---|
| consumer_key | Surrogate Key | no | PK | – | – | – | Surrogate key of the consumer. | – |
| subject_id | Identifier | no | AK1 | – | length 1..100 | – | Client ID of the consumer's application in the identity provider, the subject of its token; recorded on its first request. | FR-18; GLOSSARY client ID |

## report
**Report** – One document of one report type, accepted at a consumer's request, rendered asynchronously and kept for a limited time.
Concept: report · System of record: report-service
Kind: transaction · Subject areas: Reports · Exposed: yes

| Column | Domain | Null | Key | Validation rule | Constraint | Class | Definition | Origin |
|---|---|---|---|---|---|---|---|---|
| report_key | Surrogate Key | no | PK | – | – | – | Surrogate key of the report. | – |
| report_uid | Public Identifier | no | AK1 | – | – | – | Identifier of the report in the API. | – |
| consumer_key | Surrogate Key | no | FK | – | rule: only this consumer reads the report (BR-04) | – | The consumer that requested the report and alone may read it. | FR-12; BR-04 |
| report_type_code | Code | no | – | Report Type | – | – | Kind of report, which fixes its template, its format, the role that creates it and the consistency check of its input. | FR-19; FR-21; FR-22; BR-03; BR-10; BR-11; BR-12; GLOSSARY report type |
| format_code | Code | no | – | Report Format | rule: pdf for recipe_card and csv for bill_of_materials (BR-07) | – | Format of the report's file, the one format of its report type. | FR-21; FR-22; BR-07 |
| template_version_num | Entity Number | no | – | – | pattern ^[1-9][0-9]*$ | – | Number of the template version current when the report was accepted, which renders it and is printed in its footer; versions start at 1. | FR-16; FR-21; FR-22; BR-05; SRC-05@v1 |
| acceptance_ts | Timestamp | no | – | – | – | – | When the service accepted the report's valid input and answered 202; the report's generation time bound of 120 seconds runs from it. | FR-21; FR-22; FR-23; FR-25; BR-14; BR-15; SRC-02@v2 §1.1 |
| report_status_code | Code | no | – | Report Status | – | – | Stage of the report in its lifecycle as last recorded: queued from its acceptance, generating while a worker renders it, then available or failed; an available report becomes expired when its file is deleted. A read computes the current stage from the times, so a queued or generating report past its time bound reads failed and an available one past its expiry reads expired. | FR-23; FR-24; FR-25; BR-14; BR-15; GLOSSARY report state |
| generation_ts | Timestamp | yes | – | – | rule: null exactly until the report is rendered (BR-07) | – | When rendering of the report started, the time printed on it; the report became available a few seconds later, when its file was stored; null while the report is queued or generating and for a failed report. | FR-23; FR-24; SRC-05@v1; SRC-06@v1 |
| expiry_ts | Timestamp | yes | – | – | check: expiry_ts > generation_ts, rule: 7 days after the report became available, when its file was stored a few seconds after generation_ts, and null exactly when generation_ts is null (BR-08) | – | When the report's file is deleted, 7 days after the report became available; one year later its record is deleted too; null until the report is rendered. | FR-24; BR-08; SRC-02@v2 §4.1 |
| page_cnt | Count | yes | – | – | >= 1, rule: null exactly when format_code is csv or the report is not rendered (BR-07) | – | Number of pages of a rendered PDF report; null for a CSV report, which has no pages, and until the report is rendered. | FR-23; SRC-01@v1 |
| file_name | Name | no | – | – | length 1..200 | – | Name the file is downloaded under, such as KN-07_v3.pdf, derived from the input at acceptance. | FR-03; SRC-01@v1 |
| file_size_cnt | Count | yes | – | – | range 1..10485760, rule: null exactly until the report is rendered (BR-07) | – | Size of the report file in bytes, at most 10 MB, checked before the file is stored; null until the report is rendered and for a failed report. | BR-13; GLOSSARY report file |
| error_code | Code | yes | – | Report Error | rule: not null exactly when the report is failed (FR-25) | – | Why the report failed; null unless the report is failed. | FR-23; FR-25; BR-13; BR-15 |
| failure_ts | Timestamp | yes | – | – | rule: not null exactly when the report is failed; its record is deleted one year later (BR-08) | – | When the report failed: when its rendering ended in an error, or its acceptance time plus the time bound for a timeout; null unless the report is failed; not shown in the API. | FR-24; FR-25; BR-08; BR-15 |

## report_file
**Report File** – The rendered PDF or CSV file of a report, kept until the report expires.
Concept: report file · System of record: report-service
Kind: technical · Subject areas: Reports

| Column | Domain | Null | Key | Validation rule | Constraint | Class | Definition | Origin |
|---|---|---|---|---|---|---|---|---|
| report_key | Surrogate Key | no | PK, FK | – | – | – | The report this file belongs to. | FR-03 |
| blob_name | Name | no | AK1 | – | length 1..100, rule: the report's report_uid (36 characters) and its format_code as extension, so 40 characters, within the limit; deleted with its blob when the report expires (BR-08) | personal | Name of the blob in the report files container that holds the file's bytes, such as <report_uid>.pdf; the name carries no business data, its class is the class of the blob it names. The blob holds a formula's composition or a configuration's costs, both business secrets, and is the only copy of them the service keeps; a recipe card also prints the approver's name when the consumer sends it, so the blob may hold an employee's personal data for the report's 7 days; the class is personal, the stricter of the two, and the blob stays a business secret. | FR-03; FR-20; FR-24; BR-07; BR-08; BR-09; BR-13; SRC-02@v2 §3.3, §4.1; GLOSSARY approver |

## report_input
**Report Input** – The input a consumer sent to create one report, kept only while the report is queued or generating, with the trace ID of the request that accepted it.
Concept: report input · System of record: the consumer
Kind: technical · Subject areas: Reports

| Column | Domain | Null | Key | Validation rule | Constraint | Class | Definition | Origin |
|---|---|---|---|---|---|---|---|---|
| report_key | Surrogate Key | no | PK, FK | – | – | – | The report rendered from this input. | FR-21; FR-22 |
| input_json | Structure | no | – | – | rule: deleted when the report leaves the states queued and generating (BR-09) | personal | The validated recipe card or bill of materials input in the API's JSON form, rendered by the worker. It shows a formula's composition or a configuration's costs, both business secrets, and a recipe card's may hold the approver's name, an employee's personal data; the class is personal, the stricter of the two, and the input stays a business secret; never logged or returned. | NFR-11; BR-09; SRC-02@v2 §3.3; GLOSSARY report input; GLOSSARY approver |
| trace_id | Identifier | no | – | – | pattern ^[0-9a-f]{32}$ | – | W3C trace ID of the request that accepted the report, written on every log entry about its rendering. | NFR-12; SRC-02@v2 §5.1 |

## request_cnt
**Request Count** – The number of calls one consumer made to the API in one second of the database clock, kept until a purge runs more than a minute after that second.
Concept: request count · System of record: report-service
Kind: technical · Subject areas: Consumers

| Column | Domain | Null | Key | Validation rule | Constraint | Class | Definition | Origin |
|---|---|---|---|---|---|---|---|---|
| request_cnt_key | Surrogate Key | no | PK | – | – | – | Surrogate key of the request count. | – |
| subject_id | Identifier | no | AK1 | – | length 1..100 | – | Client ID of the consumer's application in the identity provider, the subject of the token that made the calls; no reference to the consumer, which a consumer that only reads does not have. | NFR-02; FR-18; GLOSSARY client ID |
| window_ts | Timestamp | no | AK1 | – | rule: a whole second of the database clock; deleted by the first purge more than a minute after it (ADR-0003) | – | Start of the second of the database clock in which the calls were made; every API replica counts in the same second. | NFR-02; ADR-0003 |
| call_cnt | Count | no | – | – | >= 1, rule: a call over the request limit in its second (RATE_LIMIT_PER_SECOND, 20 by default) is refused with 429 (NFR-02) | – | Number of calls the consumer made in the second, refused calls included; one statement per call increments it. | NFR-02; ADR-0003 |

## Validation rules

### Report Type
List – Kind of report a consumer can request.

| Value | Display name |
|---|---|
| recipe_card | Recipe card |
| bill_of_materials | Bill of materials |

### Report Format
List – Format of a report's file.

| Value | Display name |
|---|---|
| pdf | PDF |
| csv | CSV |

### Report Status
List – Stage of a report in its lifecycle.

| Value | Display name |
|---|---|
| queued | Queued |
| generating | Generating |
| available | Available |
| failed | Failed |
| expired | Expired |

### Report Error
List – Why a report failed.

| Value | Display name |
|---|---|
| generation_timeout | Generation timed out |
| file_too_large | File too large |
| generation_failed | Generation failed |
