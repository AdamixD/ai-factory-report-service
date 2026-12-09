# Feature Specification: Create a bill of materials in CSV

**Feature Branch**: `feat/38-bom-csv`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "US-04 (#38, epic E4 #37): a consumer with the role BillOfMaterials.Writer (blade-maker's razor configurator) submits one razor configuration's bill of materials (createBillOfMaterials, POST /v1/bills-of-materials) and gets a new report whose file is a CSV laid out as SRC-06@v1 with template bom v1; the file and its metadata are read through US-03's operations (FR-02, FR-06, FR-07, FR-08, FR-10)."

## Clarifications

### Session 2026-12-09 (feature and epic grilling with the product owner, PO 2026-12-09)

- Q: What are the bytes of the file? → A: Exactly as SRC-06@v1: UTF-8 without a byte order mark, LF line endings, a final newline, and every row padded to 7 columns with ";" (the footer lines too).
- Q: How is text containing ";", a double quote or a line break written (description, part number, configuration name)? → A: RFC 4180 quoting only when needed: such a field is enclosed in double quotes and each double quote inside it is doubled; every other field is written as is.
- Q: How is formula injection prevented (a cell that opens as a formula in a spreadsheet)? → A: A text cell that starts with "=", "+", "-", "@", a tab or a carriage return is prefixed with an apostrophe "'"; numbers are never changed.
- Q: Does the service check each line's value against its quantity and unit cost? → A: No. FR-10 (the total equals the sum of the line values) stays the only consistency rule of a bill of materials; the values are blade-maker's calculation (BR-12).
- Q: What does the line "Wygenerowano:" print? → A: The date only, as yyyy-mm-dd, in Europe/Warsaw, as SRC-06@v1.
- Q: Do amounts of 1000 or more carry a thousands separator? → A: No: `1234,50`, the same number format as the recipe card.
- Q: Under which name is the file downloaded? → A: `<configurationId>.csv`, with every character other than letters A–Z and a–z, digits, ".", "_" and "-" replaced by "_" (`cfg-0042.csv`), like the recipe card's `<code>_v<version>.pdf`.
- Q: What is the scope of epic E4? → A: US-04 only.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - blade-maker gets the bill of materials of a configuration (Priority: P1)

blade-maker's razor configurator sends the parts of one razor configuration with their quantities, unit costs,
line values and total, and receives a report whose CSV file Product Engineering opens as the reference bill of
materials.

**Why this priority**: it is the story's purpose (FR-02, FR-06) and replaces DocGen 1.x's bill of materials (SRC-02@v1 §6).

**Independent Test**: create a bill of materials from the reference input and compare the downloaded file with SRC-06@v1 byte by byte, apart from the generation date and the template line.

**Acceptance Scenarios**:

1. **Given** a consumer with the role BillOfMaterials.Writer and the reference input of SRC-04@v1 (as the contract corrects it: string amounts, `qty` on every line, line values and the total 4.96 added, no unknown fields), **When** it creates a bill of materials, **Then** the answer is 201 with a `Location` of the new report and its metadata: type bill of materials, format CSV, template version 1, no page count, available, expiring 30 days after its creation.
2. **Given** that report, **When** the consumer downloads its file, **Then** the file is `text/csv`, named `cfg-0042.csv`, and its bytes equal SRC-06@v1 with the generation date of the day it was created and, after the line "Wygenerowano:", the line "Szablon: bom v1" padded to 7 columns.
3. **Given** any valid input, **When** the file is rendered, **Then** its header reads `Lp;Nr części;Opis;Typ;Ilość;Cena jedn. [<currency>];Wartość [<currency>]` with the input's currency, one row per line in input order numbered from 1, each component type as its Polish label (handle – rączka, head – głowica, blade_set – ostrza, cartridge – wkład, guard – osłona), the row `;;;;;RAZEM;<total>`, then `Konfiguracja: <configurationId> <configurationName>`, `Wygenerowano: <yyyy-mm-dd>` and `Szablon: bom v<N>`, each padded to 7 columns.
4. **Given** amounts such as `12.5`, `0` and `1234.5`, **When** the file is rendered, **Then** they read `12,50`, `0,00` and `1234,50`: two decimals, a decimal comma, no thousands separator; a quantity is written as an integer.

---

### User Story 2 - Inconsistent or invalid inputs are refused (Priority: P1)

**Why this priority**: a bill of materials whose total does not match its lines, or whose input does not follow the contract, must not become a report (FR-08, FR-10).

**Independent Test**: send the cases of the invariant vector `bom-total-equals-lines` and inputs with each kind of schema error, and check the problem's `errors[]` and that no report exists.

**Acceptance Scenarios**:

1. **Given** an input whose total differs from the sum of its line values by one cent, **When** the bill of materials is requested, **Then** the answer is 422 with the error code `total-not-sum-of-lines` and no report is created.
2. **Given** an input with a missing, misnamed or unknown field, a JSON number in place of a decimal string, an amount with three decimals, a component type outside the closed list, a currency that is not three capital letters, a quantity of 0 or one that is not a JSON integer, no lines or 201 lines, **When** the bill of materials is requested, **Then** the answer is 422 naming each offending field and no report is created.
3. **Given** a line whose value is not its quantity times its unit cost but whose values still sum to the total, **When** the bill of materials is requested, **Then** the answer is 201: the service does not recompute a line.

---

### User Story 3 - Only allowed consumers create a bill of materials (Priority: P1)

**Why this priority**: the bill of materials holds a configuration's costs, a business secret; FR-18 and FR-19 apply to it as to the recipe card.

**Independent Test**: request a bill of materials without a token, with an expired token and with a token that lacks the role.

**Acceptance Scenarios**:

1. **Given** a request without a bearer token or with one the identity provider did not issue for this API, **When** the bill of materials is requested, **Then** the answer is 401 and no report is created.
2. **Given** a token without the role BillOfMaterials.Writer (for example one with RecipeCard.Writer only), **When** the bill of materials is requested, **Then** the answer is 403 and no report is created.
3. **Given** a bill of materials created by one consumer, **When** another consumer reads its metadata or file, **Then** the answer is 404 (FR-12, through US-03's operations).

---

### User Story 4 - Text in the file is safe to open (Priority: P2)

**Why this priority**: descriptions and part numbers come from the configurator's users; the file must keep its columns and must not run anything when opened in a spreadsheet (PO 2026-12-09).

**Independent Test**: create bills of materials whose texts contain ";", a double quote, a line break or a leading "=", and parse the file.

**Acceptance Scenarios**:

1. **Given** a description `Blade; "Pro" 5`, **When** the file is rendered, **Then** the cell reads `"Blade; ""Pro"" 5"` and the row still has 7 columns.
2. **Given** a description with a line break, **When** the file is rendered, **Then** the cell is enclosed in double quotes and keeps the line break; a CSV reader returns the row with 7 columns.
3. **Given** a part number `=HYPERLINK("x")` or a description starting with "+", "-", "@", a tab or a carriage return, **When** the file is rendered, **Then** the cell starts with an apostrophe followed by the text as sent (quoted when it also contains ";", a double quote or a line break).
4. **Given** a configuration name starting with "=", **When** the file is rendered, **Then** the footer cell reads `Konfiguracja: <id> =…` unchanged: it starts with its label, not with the consumer's text.

### Edge Cases

- Texts at their limits (part number and configuration ID 50, description and configuration name 200 characters) and 200 lines are accepted and written in full.
- Polish letters and other non-ASCII characters in texts are written as UTF-8, as sent.
- A whitespace-only or leading-space text has length and is written as sent; the service does not trim the consumer's text.
- Two lines with the same part number are written as two rows: the service does not merge or check part numbers.
- A total of `0` with lines of value `0` is consistent and accepted.
- An amount with one decimal or none (`12.5`, `12`) is valid (the contract's `Money`); its sum is compared exactly, without rounding.
- A configuration ID made only of unsafe characters (`ä/ö`) still gives a file name (`___.csv`).
- The `type` field of SRC-04@v1 and the line fields `width` and `quantity` are unknown to the contract and refused (FR-08).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The service MUST create a bill of materials report from a valid input of a consumer with the role BillOfMaterials.Writer, answer 201 with the report's metadata and its `Location`, and keep the file for download (FR-02, FR-19).
- **FR-002**: The file MUST be laid out as SRC-06@v1 (FR-06): the header row with the input's currency in the two amount headings, one row per input line in input order with its ordinal number from 1, the part number, the description, the component type's Polish label, the quantity, the unit cost and the line value; the row "RAZEM" with the total in the last column; then the lines "Konfiguracja: <configurationId> <configurationName>", "Wygenerowano: <date>" and "Szablon: bom v<N>".
- **FR-003**: The file MUST be UTF-8 without a byte order mark, with LF line endings and a final newline, every row with exactly 7 columns separated by ";" (PO 2026-12-09).
- **FR-004**: Amounts MUST be written with two decimals, rounded half up, a decimal comma and no thousands separator; quantities as integers (FR-07, PO 2026-12-09).
- **FR-005**: The generation date MUST be the date of the report's generation time in Europe/Warsaw, as yyyy-mm-dd (PO 2026-12-09).
- **FR-006**: A field containing ";", a double quote, a carriage return or a line feed MUST be enclosed in double quotes with each inner double quote doubled; no other field is quoted (PO 2026-12-09).
- **FR-007**: A text cell whose content starts with "=", "+", "-", "@", a tab or a carriage return MUST be prefixed with an apostrophe; numeric cells MUST NOT change (PO 2026-12-09).
- **FR-008**: An input that breaks the contract's schema MUST be refused with 422 naming each offending field, with the existing codes, and create no report (FR-08).
- **FR-009**: An input whose total differs from the sum of its line values MUST be refused with 422 and the code `total-not-sum-of-lines`, and create no report (FR-10, BR-11, the vector `bom-total-equals-lines`); no other consistency check is made (PO 2026-12-09).
- **FR-010**: The report MUST record format CSV, no page count, template version 1 (the current version of template bom) and the file name `<configurationId>.csv` with unsafe characters replaced by "_"; a later template version MUST NOT change it (FR-16, PO 2026-12-09).
- **FR-011**: The report's metadata, file, owner-only access and 30-day retention MUST work through US-03's operations as for a recipe card (FR-03, FR-04, FR-12, FR-13).
- **FR-012**: The contract MUST describe createBillOfMaterials as built: no `x-planned` marker is left in `contracts/openapi.yaml` (core T-29, the P5 gate).
- **FR-013**: The input MUST NOT be stored or logged; logs carry only the report's metadata (BR-09, NFR-05).

### Key Entities

- **Bill of materials input**: one razor configuration as blade-maker's configurator computed it: its ID and name, the currency of every amount, 1–200 lines and the total. Never stored (BR-09).
- **Bill of materials line**: one part of the configuration: part number, description, component type from the closed list, quantity, unit cost and line value.
- **Report** (existing): now also of type bill of materials, format CSV, without pages.
- **Report file** (existing): the stored CSV, a business secret (a configuration's costs), kept until the report expires.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The bill of materials of the reference configuration is byte for byte the reference file SRC-06@v1, apart from the generation date and the added template line.
- **SC-002**: Every case of the invariant vector `bom-total-equals-lines` gives the expected answer (201, or 422 with its code).
- **SC-003**: Every row of every generated file has exactly 7 columns when read by a standard CSV reader with ";" as the separator, whatever the consumer's texts contain.
- **SC-004**: No `x-planned` marker is left in the contract, and the contract gates and the breaking-change check pass.
- **SC-005**: A bill of materials of 200 lines is created within the generation time of NFR-01 (under 3 s).

## Assumptions

- The template line "Szablon: bom v<N>" is the deliberate deviation of FR-06 from SRC-06@v1; no other wording or label changes.
- Creating a bill of materials needs no data model or database change: the report and report file tables already hold the type bill of materials, the format CSV and a null page count (docs/data-model.md, BR-07).
- The download's media type is `text/csv`, as US-03 already serves for a CSV report; any charset parameter is the plan's choice.
- No new metric or log event: report creation logs the same metadata as a recipe card (NFR-05, NFR-07).
- The request size limit (NFR-03, 413) and the request rate limit (NFR-02, 429) apply as for every operation.
- XLSX (FR-17, E6), a per-line value check and object storage for files (E5) are out of scope.

## Sources *(mandatory)*

| Source | Reference | Used for |
|---|---|---|
| #38 | US-04, epic E4 #37 | scope, decisions already made |
| FR-02, FR-06, FR-07, FR-08, FR-10 | docs/requirements/requirements.md (accepted 2026-12-09) | creation, layout, precision, strict input, total check |
| FR-03, FR-04, FR-12, FR-13, FR-16, FR-18, FR-19 | docs/requirements/requirements.md | download, metadata, access, retention, template versions, authentication, role |
| NFR-01, NFR-02, NFR-03, NFR-05 | docs/requirements/requirements.md | generation time, rate limit, size limit, no contents stored |
| SRC-06@v1 | docs/sources/SRC-06-bom-reference/v1 | the reference CSV: bytes, columns, Polish labels |
| SRC-04@v1 | docs/sources/SRC-04-bom-sample/v1 | the reference input |
| SRC-02@v1 | §6.2, §7.1 | results match the references; CSV now, XLSX later |
| docs/domain-model.md | BR-07, BR-09, BR-11, BR-12 | format per type, no input stored, total rule, rendering only |
| docs/GLOSSARY.md | bill of materials, component type, configuration | terms and Polish labels |
| contracts/openapi.yaml | 0.3.0, createBillOfMaterials, BillOfMaterialsInput, BomLine, Money | the operation's contract |
| tests/vectors/bom-total-equals-lines.json | BR-11, FR-10 | the total rule's cases and error code |
| US-03 | specs/027-report-metadata-download/ (#31) | metadata, download, retention of every report |
| E4 | docs/roadmap.md (#37) | epic scope |
