# Requirements register

Single register of functional (FR) and non-functional (NFR) requirements. The
`af-requirements` skill maintains it.

Rules:
- IDs are never reused. A changed requirement gets a new row; the old row becomes `deprecated (→ FR-NN)`.
- New rows are appended at the end of their table, with the next free ID (`python3 scripts/next_id.py`: `develop` and every open pull request).
- Acceptance criteria use EARS (`WHEN … THE SYSTEM SHALL …`, `IF … THEN …`, `WHILE …`).
- Status flow: `proposed → accepted → implemented → verified`, or `deprecated (→ ID)`.
- Source cites a source material as `SRC-NN@vN §<section>` (`docs/sources/README.md`).
- Changes after the baseline are change requests `CR-NNN` in `changes.md`; Source cites them.
- CI (`Document IDs`) rejects duplicate IDs; CI (`Sources`) rejects citations of unknown sources.

## Functional requirements

| ID | Requirement | MoSCoW | Phase | Acceptance criterion (EARS) | Source | Status |
|---|---|---|---|---|---|---|
| FR-01 | Create a recipe card report in PDF | Must | P4 | WHEN a consumer allowed the recipe card submits a valid recipe card input THE SYSTEM SHALL render it as a PDF with the current template version and return the new report's ID. | SRC-02@v1 §6.2; SRC-05@v1; grilling 2026-12-09; G-1, G-2 | proposed |
| FR-02 | Create a bill of materials report in CSV | Must | P4 | WHEN a consumer allowed the bill of materials submits a valid bill of materials input THE SYSTEM SHALL render it as a CSV with the current template version and return the new report's ID. | SRC-02@v1 §6.2; SRC-06@v1; grilling 2026-12-09; G-1, G-2 | proposed |
| FR-03 | Download a report's file | Must | P4 | WHEN a consumer requests the file of one of its available reports THE SYSTEM SHALL return the file in the format of its report type. | SRC-01@v1; grilling 2026-12-09; G-2 | proposed |
| FR-04 | Read a report's metadata | Must | P4 | WHEN a consumer requests one of its reports THE SYSTEM SHALL return its report type, format, template version, creation and expiry time, page count and whether its file is still available. | SRC-01@v1; grilling 2026-12-09; G-2 | proposed |
| FR-05 | Recipe card layout matches the reference | Must | P4 | WHEN the system renders a recipe card THE SYSTEM SHALL lay it out as SRC-05@v1: the header, the composition by phase with INCI name, trade name, % w/w and mass for the batch, the total row, the allergens and the section heading the consumer sent (no heading when none is sent), an empty approver line with the approval date, and a footer with the generation time, template ID and version and the page number, in Polish with pl-PL number formats. | SRC-05@v1; SRC-03@v1; grilling 2026-12-09; G-3 | proposed |
| FR-06 | Bill of materials layout matches the reference | Must | P4 | WHEN the system renders a bill of materials THE SYSTEM SHALL write it as SRC-06@v1: semicolon-separated columns Lp, Nr części, Opis, Typ, Ilość, Cena jedn. and Wartość with the input's currency in the headings, the component type as its Polish label, the RAZEM row, and the configuration and generation date lines, with pl-PL number formats. | SRC-06@v1; SRC-04@v1; grilling 2026-12-09; G-3 | proposed |
| FR-07 | Output number precision | Must | P4 | WHEN the system formats a number in a report THE SYSTEM SHALL show % w/w with 2 decimals, masses in grams with 1, prices and values with 2 and allergen shares with 4, with a decimal comma. | SRC-05@v1; SRC-06@v1; grilling 2026-12-09; G-3 | proposed |
| FR-08 | Strict input schema | Must | P4 | IF an input has a missing, misnamed or unknown field, a value of the wrong type, a decimal that is not a string with a decimal point, the value "q.s." or a component type outside the closed list THEN THE SYSTEM SHALL refuse it with 422, name each offending field and create no report. | SRC-03@v1; SRC-04@v1; grilling 2026-12-09; G-2 | proposed |
| FR-09 | Recipe card shares sum to 100 | Must | P4 | IF the ingredient shares of a recipe card input do not sum to exactly 100 THEN THE SYSTEM SHALL refuse it with 422 and create no report. | grilling 2026-12-09; G-2 | proposed |
| FR-10 | Bill of materials total equals its lines | Must | P4 | IF the total of a bill of materials input differs from the sum of its line values THEN THE SYSTEM SHALL refuse it with 422 and create no report. | SRC-06@v1; grilling 2026-12-09; G-2 | proposed |
| FR-11 | Report types allowed per consumer | Must | P4 | IF a consumer requests a report type it is not allowed THEN THE SYSTEM SHALL refuse it with 403 and create no report. | grilling 2026-12-09; G-2 | proposed |
| FR-12 | Consumers see only their own reports | Must | P4 | IF a consumer requests a report another consumer created THEN THE SYSTEM SHALL answer 404, as for an unknown report. | grilling 2026-12-09; G-2 | proposed |
| FR-13 | Report retention | Must | P4 | WHEN 30 days have passed since a report was created THE SYSTEM SHALL delete its file and answer later requests for it with 410; IF a report ID is unknown THEN THE SYSTEM SHALL answer 404. | SRC-02@v1 §4; grilling 2026-12-09; G-2 | proposed |
| FR-14 | API key authentication | Must | P4 | IF a request has no X-API-Key header, or a key that is unknown, expired or revoked THEN THE SYSTEM SHALL refuse it with 401. | SRC-02@v1 §3.1; grilling 2026-12-09; G-2 | proposed |
| FR-15 | API key rotation | Must | P4 | WHILE a consumer has two active keys THE SYSTEM SHALL accept both; an API key SHALL expire 90 days after it is issued, and the service team issues and revokes keys outside the consumer API. | SRC-02@v1 §3.2; grilling 2026-12-09; G-2 | proposed |
| FR-16 | Template versions | Must | P4 | WHEN the system creates a report THE SYSTEM SHALL render it once with the current version of its template and record that version; a later template version SHALL NOT change an existing report. | SRC-05@v1; grilling 2026-12-09; G-2 | proposed |
| FR-17 | Bill of materials in XLSX | Could | later | WHEN a consumer allowed the bill of materials in XLSX submits a valid input THE SYSTEM SHALL render it as an XLSX workbook. | SRC-02@v1 §7.1; SRC-01@v1; grilling 2026-12-09; G-2 | proposed |

## Non-functional requirements

| ID | Requirement | MoSCoW | Phase | Acceptance criterion (EARS) | Source | Status |
|---|---|---|---|---|---|---|
| NFR-01 | Generation time | Must | P4 | WHILE request rates stay within the limits THE SYSTEM SHALL create reports of up to 5 pages in under 3 s at the 95th percentile. | SRC-02@v1 §1.1 | proposed |
| NFR-02 | Request rate per consumer | Must | P4 | IF a consumer sends more than 20 requests per second THEN THE SYSTEM SHALL refuse the excess with 429 and a Retry-After header. | SRC-02@v1 §1.2; grilling 2026-12-09 | proposed |
| NFR-03 | Request size limit | Must | P4 | IF a request body exceeds 1 MB THEN THE SYSTEM SHALL refuse it with 413. | SRC-02@v1 §1.3; grilling 2026-12-09 | proposed |
| NFR-04 | Availability | Must | P5 | WHILE it is a working day between 7:00 and 19:00 CET THE SYSTEM SHALL be available 99.5 % of the time; outside those hours availability is best effort. | SRC-02@v1 §2.1 | proposed |
| NFR-05 | No contents in logs or storage | Must | P4 | WHEN the system handles a request THE SYSTEM SHALL log only metadata and SHALL NOT store the input data or log request or report contents. | SRC-02@v1 §3.3; grilling 2026-12-09 | proposed |
| NFR-06 | Structured logs with trace ID | Must | P4 | WHEN the system writes a log entry THE SYSTEM SHALL write it as JSON with the trace_id taken from the request's traceparent header. | SRC-02@v1 §5.1 | proposed |
| NFR-07 | Metrics | Must | P4 | WHEN the system finishes a request THE SYSTEM SHALL record the number of reports per report type and consumer, the generation time and the errors. | SRC-02@v1 §5.2 | proposed |
| NFR-08 | Container delivery | Must | P4 | WHEN the service is released THE SYSTEM SHALL ship as a container image that runs its migrations and answers /health and /ready; the target platform is chosen before the production release. | grilling 2026-12-09 | proposed |
