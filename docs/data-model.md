# Data model – report-service

The logical relational model of what report-service stores: the reports it generated, their files
until they expire, and the consumers that requested them. Derived from `docs/domain-model.md`, the
register (FR-01..FR-20 with CR-001 and CR-002; the retention of FR-24 under CR-003) and SRC-01@v1,
SRC-02@v2, SRC-05@v1 and SRC-06@v1. The inputs of a report (formulas, configurations) are never
stored (BR-09); the consistency checks of the inputs (BR-10, BR-11) and the rendering-only rule
(BR-12) apply to requests, not to stored data, and their cases are the invariant vectors in
`tests/vectors/`. Report files stay in the database, up to 10 MB each (BR-13), a deliberate
deviation from GR-DATA-018 until the platform brings object storage (roadmap E5). Terms:
`docs/GLOSSARY.md`.

![Logical ER diagram](generated/data-model/Report%20Service_logical.svg)
![Physical ER diagram](generated/data-model/Report%20Service_physical.svg)

## Relationships

| Parent | Child | Foreign key | Type | Phrase (parent → child) | Phrase (child → parent) | Cardinality (parents per child : children per parent) | On delete |
|---|---|---|---|---|---|---|---|
| consumer | report | consumer_key | non-identifying | requests | is requested by | 1 : 0..n | restrict |
| report | report_file | report_key | identifying | is stored as | stores | 1 : 0..1 | cascade |

## consumer
**Consumer** – A product that requests reports from the service through its API.
Concept: consumer · System of record: identity provider
Kind: master · Subject areas: Consumers

| Column | Domain | Null | Key | Validation rule | Constraint | Class | Definition | Origin |
|---|---|---|---|---|---|---|---|---|
| consumer_key | Surrogate Key | no | PK | – | – | – | Surrogate key of the consumer. | – |
| subject_id | Identifier | no | AK1 | – | length 1..100 | – | Client ID of the consumer's application in the identity provider, the subject of its token; recorded on its first request. | FR-18; GLOSSARY client ID |

## report
**Report** – One generated document of one report type, created at a consumer's request and kept for a limited time.
Concept: report · System of record: report-service
Kind: transaction · Subject areas: Reports · Exposed: yes

| Column | Domain | Null | Key | Validation rule | Constraint | Class | Definition | Origin |
|---|---|---|---|---|---|---|---|---|
| report_key | Surrogate Key | no | PK | – | – | – | Surrogate key of the report. | – |
| report_uid | Public Identifier | no | AK1 | – | – | – | Identifier of the report in the API. | – |
| consumer_key | Surrogate Key | no | FK | – | rule: only this consumer reads the report (BR-04) | – | The consumer that requested the report and alone may read it. | FR-12; BR-04 |
| report_type_code | Code | no | – | Report Type | – | – | Kind of report, which fixes its template, its format, the role that creates it and the consistency check of its input. | FR-01; FR-02; FR-19; BR-03; BR-10; BR-11; BR-12; GLOSSARY report type |
| format_code | Code | no | – | Report Format | rule: pdf for recipe_card and csv for bill_of_materials (BR-07) | – | Format of the report's file, the one format of its report type. | FR-01; FR-02; BR-07 |
| template_version_num | Entity Number | no | – | – | pattern ^[1-9][0-9]*$ | – | Number of the template version the report was rendered with, printed in its footer; versions start at 1. | FR-16; BR-05; SRC-05@v1 |
| report_status_code | Code | no | – | Report Status | – | – | Stage of the report in its lifecycle: available until it expires; a report exists only once generated, so there is no pending or failed state. | FR-24; BR-06; GLOSSARY report |
| generation_ts | Timestamp | no | – | – | – | – | When the report was rendered and became available, printed on it; its retention runs from this moment. | FR-04; FR-24; SRC-05@v1; SRC-06@v1 |
| expiry_ts | Timestamp | no | – | – | check: expiry_ts > generation_ts, rule: 7 days after generation_ts, when the report became available (BR-08) | – | When the report's file is deleted; one year later its record is deleted too. | FR-24; BR-08; SRC-02@v2 §4.1 |
| page_cnt | Count | yes | – | – | >= 1, rule: null exactly when format_code is csv (BR-07) | – | Number of pages of a PDF report; null for a CSV report, which has no pages. | FR-04; SRC-01@v1 |
| file_name | Name | no | – | – | length 1..200 | – | Name the file is downloaded under, such as KN-07_v3.pdf. | FR-03; SRC-01@v1 |
| file_size_cnt | Count | no | – | – | range 1..10485760 | – | Size of the report file in bytes, at most 10 MB, checked before the file is stored. | BR-13; GLOSSARY report file |

## report_file
**Report File** – The rendered PDF or CSV file of a report, kept until the report expires.
Concept: report file · System of record: report-service
Kind: technical · Subject areas: Reports

| Column | Domain | Null | Key | Validation rule | Constraint | Class | Definition | Origin |
|---|---|---|---|---|---|---|---|---|
| report_key | Surrogate Key | no | PK, FK | – | – | – | The report this file belongs to. | FR-03 |
| file_bin | Binary | no | – | – | rule: deleted when the report expires (BR-08) | personal | Bytes of the rendered PDF or CSV file; it shows a formula's composition or a configuration's costs, both business secrets, and is the only copy of them the service keeps. A recipe card also prints the approver's name when the consumer sends it, so the file may hold an employee's personal data for the report's 7 days; the class is personal, the stricter of the two, and the file stays a business secret. | FR-03; FR-20; FR-24; BR-08; BR-09; BR-13; SRC-02@v2 §3.3, §4.1; GLOSSARY approver |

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
| available | Available |
| expired | Expired |
