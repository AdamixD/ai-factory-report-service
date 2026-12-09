# Domain model (conceptual) – report-service

The business concepts of report-service and how they relate, independent of storage.
Terms and definitions: `docs/GLOSSARY.md`. Derived from product grilling (2026-12-09, rounds
1–3), SRC-01@v1, SRC-02@v1, SRC-05@v1 and SRC-06@v1. The formulas and configurations a report
shows are owned by the consumers; the service receives them in a request, renders the report
and keeps none of them (grilling 2026-12-09).

```mermaid
erDiagram
  CONSUMER }o--|{ REPORT_TYPE : "is allowed"
  CONSUMER ||--o{ REPORT : requests
  REPORT_TYPE ||--|| TEMPLATE : "is laid out by"
  TEMPLATE ||--|{ TEMPLATE_VERSION : has
  TEMPLATE_VERSION ||--o{ REPORT : renders
  REPORT ||--o| REPORT_FILE : "is stored as"
```

## Concepts

| Concept | Definition | System of record | Stored by this product | Lifecycle |
|---|---|---|---|---|
| consumer | A product that requests reports from the service through its API. | identity provider (an application with client credentials, CR-001) | yes, only its client ID, recorded on its first request | – |
| report type | A kind of report a consumer can request, such as the recipe card or the bill of materials; each has one template and one output format. | report-service (its repository) | no, referenced by report type code | – |
| template | The layout of one report type in one or more formats, maintained by the service team. | report-service (its repository) | no, part of the released service | – |
| template version | One numbered state of a template; a new version applies to reports created after it. | report-service (its repository) | no, referenced by template version number | [template version](#template-version) |
| report | One generated document of one report type, created at a consumer's request and kept for a limited time. | report-service | yes | [report](#report) |
| report file | The rendered PDF or CSV file of a report, kept until the report expires. | report-service | yes | – |

## Relationships

| From | Phrase (from → to) | To | Phrase (to → from) | To per from | From per to | Origin |
|---|---|---|---|---|---|---|
| consumer | is allowed | report type | is allowed to | 1..n | 0..n | FR-19 (a role per report type) |
| consumer | requests | report | is requested by | 0..n | 1 | grilling 2026-12-09 |
| report type | is laid out by | template | lays out | 1 | 1 | grilling 2026-12-09 |
| template | has | template version | is a version of | 1..n | 1 | grilling 2026-12-09 |
| template version | renders | report | is rendered with | 0..n | 1 | SRC-05@v1; grilling 2026-12-09 |
| report | is stored as | report file | stores | 0..1 | 1 | FR-03; BR-08 |

Read a row as: each consumer requests 0..n reports; each report is requested by 1 consumer.

## Business rules

| ID | Rule | Origin |
|---|---|---|
| BR-01 | Dropped by CR-001: consumers have no API keys; the identity provider manages their credentials. | CR-001 |
| BR-02 | Dropped by CR-001: the lifetime and rotation of credentials are set in the identity provider. | CR-001 |
| BR-03 | A consumer creates only the report types whose role its token carries. | FR-19 |
| BR-04 | A consumer reads only the reports it requested; another consumer's report is treated as unknown. | grilling 2026-12-09 |
| BR-05 | A template has exactly one current version; a report is rendered once, with the version current at its creation, and records that version. | grilling 2026-12-09 |
| BR-06 | A report exists only after it was generated successfully. | grilling 2026-12-09 |
| BR-07 | A report is one file in the one format of its report type. | grilling 2026-12-09 |
| BR-08 | A report is kept for 30 days after its creation, then its file is deleted; its record is kept for one more year, then deleted. | SRC-02@v1 §4.1; FR-13 |
| BR-09 | The service keeps no input data of a report and never logs request or report contents. | SRC-02@v1 §3.3; grilling 2026-12-09 |
| BR-10 | The shares of all ingredients of a recipe card sum to exactly 100. | grilling 2026-12-09 |
| BR-11 | The total of a bill of materials equals the sum of its line values. | SRC-06@v1; grilling 2026-12-09 |
| BR-12 | The service computes no business value of a consumer's domain; it checks consistency and formats what it received. | grilling 2026-12-09 |
| BR-13 | A report file is at most 10 MB; it is kept in the service's database until the platform brings object storage (roadmap E5). | grilling 2026-12-09 (T-01, #9) |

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
  [*] --> available : generated successfully
  available --> expired : 30 days after creation
  expired --> deleted : one year after expiry
  deleted --> [*]
```
