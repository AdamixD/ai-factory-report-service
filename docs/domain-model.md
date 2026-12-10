# Domain model (conceptual) – report-service

The business concepts of report-service and how they relate, independent of storage.
Terms and definitions: `docs/GLOSSARY.md`. Derived from product grilling (2026-12-09, rounds
1–3), SRC-01@v1, SRC-02@v1, SRC-02@v2 (CR-003), SRC-05@v1 and SRC-06@v1. The formulas and
configurations a report shows are owned by the consumers; the service receives them in a
request, keeps them only until the report is rendered or fails, and keeps nothing of them but
the rendered report (grilling 2026-12-09, CR-003).

```mermaid
erDiagram
  CONSUMER }o--|{ REPORT_TYPE : "is allowed"
  CONSUMER ||--o{ REPORT : requests
  REPORT_TYPE ||--|| TEMPLATE : "is laid out by"
  TEMPLATE ||--|{ TEMPLATE_VERSION : has
  TEMPLATE_VERSION ||--o{ REPORT : renders
  REPORT ||--o| REPORT_FILE : "is stored as"
  REPORT ||--o| REPORT_INPUT : "is rendered from"
```

## Concepts

| Concept | Definition | System of record | Stored by this product | Lifecycle |
|---|---|---|---|---|
| consumer | A product that requests reports from the service through its API. | identity provider (an application with client credentials, CR-001) | yes, only its client ID, recorded on its first request | – |
| report type | A kind of report a consumer can request, such as the recipe card or the bill of materials; each has one template and one output format. | report-service (its repository) | no, referenced by report type code | – |
| template | The layout of one report type in its one format, maintained by the service team. | report-service (its repository) | no, part of the released service | – |
| template version | One numbered state of a template; a new version applies to reports created after it. | report-service (its repository) | no, referenced by template version number | [template version](#template-version) |
| report | One document of one report type, accepted at a consumer's request, generated asynchronously and kept for a limited time (CR-003). | report-service | yes | [report](#report) |
| report input | The data a consumer sent to create a report, kept only until the report is rendered or fails (CR-003). | the consumer | yes, only while its report is queued or generating (BR-09, BR-15) | – |
| report file | The rendered PDF or CSV file of a report, kept until the report expires. | report-service | yes | – |
| request count | The number of calls one consumer made to the API in one second of the database clock, kept until a purge runs more than a minute after that second. | report-service | yes, until the first purge more than a minute after its second: by hand today, hourly on the platform (NFR-02, ADR-0003, T-05) | – |

## Relationships

| From | Phrase (from → to) | To | Phrase (to → from) | To per from | From per to | Origin |
|---|---|---|---|---|---|---|
| consumer | is allowed | report type | is allowed to | 1..n | 0..n | FR-19 (a role per report type) |
| consumer | requests | report | is requested by | 0..n | 1 | grilling 2026-12-09 |
| report type | is laid out by | template | lays out | 1 | 1 | grilling 2026-12-09 |
| template | has | template version | is a version of | 1..n | 1 | grilling 2026-12-09 |
| template version | renders | report | is rendered with | 0..n | 1 | SRC-05@v1; grilling 2026-12-09 |
| report | is stored as | report file | stores | 0..1 | 1 | FR-03; BR-08 |
| report | is rendered from | report input | is rendered into | 0..1 | 1 | CR-003; NFR-11; BR-09 |

Read a row as: each consumer requests 0..n reports; each report is requested by 1 consumer.

## Business rules

| ID | Rule | Origin |
|---|---|---|
| BR-01 | Dropped by CR-001: consumers have no API keys; the identity provider manages their credentials. | CR-001 |
| BR-02 | Dropped by CR-001: the lifetime and rotation of credentials are set in the identity provider. | CR-001 |
| BR-03 | A consumer creates only the report types whose role its token carries. | FR-19 |
| BR-04 | A consumer reads only the reports it requested; another consumer's report is treated as unknown. | grilling 2026-12-09 |
| BR-05 | A template has exactly one current version; a report records the version current at its acceptance and is rendered once with it; a superseded version still renders the reports accepted with it. | grilling 2026-12-09; FR-16; CR-003 |
| BR-06 | Dropped by CR-003: a report exists from the acceptance of its input (BR-14). | CR-003 |
| BR-07 | An available report has one file in the one format of its report type; a queued, generating or failed report has none. | grilling 2026-12-09; CR-003 |
| BR-08 | A report's file is kept for 7 days after the report became available, then deleted and the report expires; the record of an expired or failed report is kept for one more year, then deleted. | SRC-02@v2 §4.1; FR-24; CR-003 |
| BR-09 | The service keeps a report's input only while the report is queued or generating, as a business secret that may hold personal data (the approver's name, CR-002), never returns it, and never logs request or report contents. | SRC-02@v2 §3.3; NFR-11; CR-003 |
| BR-10 | The shares of all ingredients of a recipe card sum to exactly 100. | grilling 2026-12-09 |
| BR-11 | The total of a bill of materials equals the sum of its line values. | SRC-06@v1; grilling 2026-12-09 |
| BR-12 | The service computes no business value of a consumer's domain; it checks consistency and formats what it received. | grilling 2026-12-09 |
| BR-13 | A report file is at most 10 MB. | grilling 2026-12-09 (T-01, #9) |
| BR-14 | A report exists from the moment the service accepts its valid input; it is rendered asynchronously and ends available or failed. | SRC-02@v2 §1.1; FR-21; FR-22; CR-003 |
| BR-15 | A report still queued or generating when its generation time bound has passed fails with a timeout, and its input is deleted. | FR-25; CR-003 |

## Lifecycles

### template version

```mermaid
stateDiagram-v2
  [*] --> current : released with the service
  current --> superseded : a newer version is released
  superseded --> [*]
```

### report

```mermaid
stateDiagram-v2
  [*] --> queued : valid input accepted
  queued --> generating : rendering starts
  generating --> available : rendered successfully
  queued --> failed : time bound passed
  generating --> failed : rendering fails or time bound passed
  available --> expired : 7 days after it became available
  expired --> deleted : one year after expiry
  failed --> deleted : one year after failure
  deleted --> [*]
```
