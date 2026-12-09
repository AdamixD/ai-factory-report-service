# Feature Specification: Create a recipe card in PDF, with authentication, roles and the request limit

**Feature Branch**: `feat/17-recipe-card-pdf`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "US-02 (#17, epic E3 #16): a consumer with the role RecipeCard.Writer creates a recipe card in PDF with POST /v1/recipe-cards and gets the new report's metadata; it merges the former US-01 (authentication, roles, the request limit)."

## Clarifications

### Session 2026-12-09 (feature grilling with the product owner)

- Q: US-01 has no operation of its own. Where do authentication and roles land? → A: In this story, the first with an operation: the baseline migration, `contracts/idp.yaml`, the roles and the local personas; E2 and US-01 are dropped.
- Q: Which applications does the identity provider manifest hold? → A: `formula-maker` (RecipeCard.Writer, Report.Reader) and `blade-maker` (BillOfMaterials.Writer, Report.Reader), the consumer products by name (the razor configurator is a feature of blade-maker); locally the same personas plus one without roles for the 403 tests.
- Q: Where and how is NFR-02 enforced? → A: In this story, keyed by the token's subject, counted in the memory of one instance in a fixed 1-second window; over 20 requests: 429 with `Retry-After: 1`; the probes `/health` and `/ready` are outside the limit; a shared counter store comes with the platform (E5).
- Q: Which identity provider profile? → A: The stack's `local-entra` for development and CI; the production provider is chosen with the platform (E5).
- Q: Does a Writer role read its own reports? → A: No; Report.Reader is a separate role (FR-19).
- Q: When is a consumer recorded? → A: As core's audit does: its row on its first write.
- Q: Which PDF engine? → A: WeasyPrint with Jinja2 HTML/CSS templates and DejaVu Sans (ADR-0001, accepted by the maintainer on 2026-12-09); its system packages listed with licences in `api/system-packages.txt`.
- Q: Under which name is the file downloaded? → A: `<code>_v<version>.pdf` as in SRC-01@v1 (`KN-07_v3.pdf`); characters outside `[A-Za-z0-9._-]` become `_`.
- Q: In which time zone is "Wygenerowano" printed? → A: Europe/Warsaw, as `2026-11-21 09:14` (SRC-05@v1); `generation_ts` is stored in UTC.
- Q: Where do template versions live? → A: `api/app/templates/recipe_card/v1/`; the current version is the highest number; the footer prints `szablon recipe-card v1`.
- Q: Does the organisation line of SRC-05@v1's footer stay? → A: Yes, as in the reference (fictitious data); it also marks the report as confidential (NFR-05).
- Q: Which formats appear on the card? → A: As SRC-05@v1: the approval date `dd.mm.yyyy`, the batch size `5 kg`, the column `Masa [g] (<value> <unit>)`, decimals with a comma and no thousands separator.

### Session 2026-12-09 (layout details during implementation, product owner)

- Q: Is the page header "WZÓR – karta receptury" of SRC-05@v1 printed? → A: No; it marks the reference as a sample.
- Q: How is the total row labelled? → A: `Razem`; the parenthesis "(pozostałe składniki pominięte we wzorze)" explains the sample's omitted lines.
- Q: Where is the line "Wygenerowano: … · szablon recipe-card v1 · strona X z Y" on a card of several pages? → A: In every page's footer, above the organisation line.
- Q: What is printed for an empty allergen list? → A: Nothing: the allergen section (heading and table) is left out.
- Q: How are % w/w (2 decimals) and mass (1 decimal) rounded? → A: Half up (0,125 → 0,13); the total row sums the received values, then rounds.
- Q: How is a batch size such as `5.000` kg printed? → A: Without trailing zeros, `5 kg`, also in the mass column heading.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The formula creator gets a recipe card (Priority: P1)

formula-maker sends one version of a formula to `POST /v1/recipe-cards` with its token and gets
201 with the report's metadata and `Location`; the file is the recipe card in the layout of
SRC-05@v1.

**Why this priority**: it is the first report consumers migrate from DocGen (G-1).

**Independent Test**: create the card of SRC-03@v1's formula as in SC-003 and compare the PDF's text with SRC-05@v1.

**Acceptance Scenarios**:

1. **Given** a token with RecipeCard.Writer and a valid input, **When** it is posted, **Then** the answer is 201 with `reportTypeCode` recipe_card, `formatCode` pdf, `templateVersionNum` "1", `reportStatusCode` available, `expiryTs` 30 days after `generationTs`, `pageCnt` ≥ 1, `fileName` `<code>_v<version>.pdf`, and `Location` `/v1/reports/<id>`.
2. **Given** that report, **When** its stored file is rendered to text, **Then** it shows the header, the composition by phase with % w/w (2 decimals) and mass (1 decimal) with decimal commas, the total row, the allergens with 4 decimals under the heading the consumer sent, the approval date `dd.mm.yyyy` and an empty approver line, and the footer with the generation time (Europe/Warsaw), `szablon recipe-card v1`, the page number and the organisation line.

---

### User Story 2 - Only authorised consumers create cards (Priority: P1)

**Why this priority**: FR-18 and FR-19 hold for every operation from the first one.

**Independent Test**: call the operation without a token, with an expired token and with a token of each persona.

**Acceptance Scenarios**:

1. **Given** no bearer token or an invalid or expired one, **When** a card is posted, **Then** 401 as Problem Details and no report.
2. **Given** a token without RecipeCard.Writer (blade-maker, or the persona without roles), **When** a card is posted, **Then** 403 and no report.

---

### User Story 3 - Invalid input is refused with named fields (Priority: P2)

**Acceptance Scenarios**:

1. **Given** an input with an unknown field (`locale`), a misnamed one, a decimal as a JSON number or with a comma, or `q.s.`, **When** it is posted, **Then** 422 with one `errors[]` entry per field (`pointer`, `code`) and no report.
2. **Given** shares that sum to 99.99, **When** it is posted, **Then** 422 with code `shares-not-100` (the vector `recipe-card-shares-sum`).
3. **Given** a body over 1 MB, **When** it is posted, **Then** 413.

---

### User Story 4 - The request limit holds per consumer (Priority: P3)

**Acceptance Scenarios**:

1. **Given** one consumer sends 21 requests within one second, **When** the 21st arrives, **Then** 429 with `Retry-After: 1`; another consumer in the same second is not limited.

### Edge Cases

- A rendered file over 10 MB (BR-13) is refused with 422 and no report is stored.
- A failed rendering creates no report (BR-06): 500 as Problem Details with only `type`, `title`, `status`, `trace_id`.
- The request body and the rendered content are never logged (NFR-05); logs carry metadata only.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST build `createRecipeCard` of `contracts/openapi.yaml` and remove its `x-planned` marker (FR-01, FR-05, FR-07, FR-08, FR-09, FR-16).
- **FR-002**: The system MUST authenticate every `/v1` call with the identity provider's bearer token and require the operation's role (FR-18, FR-19); the manifest `contracts/idp.yaml` declares the two applications and their roles.
- **FR-003**: The system MUST store the report (metadata) and its file in one transaction, the consumer recorded by core's audit, and keep no input data (BR-09).
- **FR-004**: The system MUST limit each consumer to 20 requests per second (NFR-02).
- **FR-005**: The baseline migration MUST create every table of `docs/generated/schema.sql`, with a model for each.

This feature changes these files of `contracts/`: `contracts/openapi.yaml` (the `x-planned` marker of `createRecipeCard`), `contracts/idp.yaml` (new).

### Key Entities

- **consumer**, **report**, **report_file**: as in `docs/data-model.md`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Contract gates 1 and 3 pass with `createRecipeCard` built; the database checks and the schema comparison pass.
- **SC-002**: A 5-page recipe card is created in under 3 s on the CI runner (NFR-01).
- **SC-003**: The rendered text of SRC-03@v1's formula (Aqua 72.23 as in SRC-05@v1, plus one test ingredient of 6.67 for the components SRC-05@v1 leaves out, so the shares sum to 100) shows every line, heading and format of SRC-05@v1; only the generation time and the extra line differ.

## Assumptions

- One instance serves the API until the platform is chosen (E5), so in-memory counters are enough.
- The product owner's decisions above stand; the maintainer accepted ADR-0001 on 2026-12-09.

## Sources *(mandatory)*

| Source | Reference | Used for |
|---|---|---|
| #17 | US-02, epic E3 #16 | scope |
| contracts/openapi.yaml | 0.1.1, createRecipeCard | operation, schemas, statuses, role |
| docs/data-model.md | consumer, report, report_file | tables |
| SRC-03@v1 | formula-sheet.sample.json | input data of the test card |
| SRC-05@v1 | WZÓR – karta receptury | layout, formats, footer |
| SRC-01@v1 | Legacy reports (DocGen 1.x) | file name |
| FR-01, FR-05, FR-07, FR-08, FR-09, FR-16, FR-18, FR-19, NFR-01, NFR-02, NFR-03, NFR-05 | docs/requirements/requirements.md | behaviour and limits |
| ADR-0001 | docs/adr/ (accepted) | PDF engine and templates |
| tests/vectors/recipe-card-shares-sum.json | BR-10 | shares check |
