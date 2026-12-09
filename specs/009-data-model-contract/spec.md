# Feature Specification: Data model and contract 0.x

**Feature Branch**: `feat/9-data-model-contract`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "T-01 (#9, epic E1 #8): derive the logical data model and the first API contract 0.x of report-service from the domain model, the accepted requirements and the sources, with the invariant vectors of its consistency checks."

## Clarifications

### Session 2026-12-09 (feature grilling with the product owner)

- Q: API keys (FR-14, FR-15, SRC-02@v1 §3.1) break core guardrails GR-AUTH-003 and GR-AUTH-004. How do consumers authenticate? → A: Change request CR-001: OAuth2 client credentials of the identity provider, one application per consumer; a role per report type (RecipeCard.Writer, BillOfMaterials.Writer, Report.Reader); FR-18 replaces FR-14, FR-19 replaces FR-11, FR-15 is withdrawn; secret rotation and the 90-day lifetime move to the identity provider's configuration; request limits stay per client ID.
- Q: Are consumer, report type and template tables? → A: No. A report stores its consumer (as the user table keyed by client ID), its report type code and its template version number; templates and their versions live in the released code.
- Q: Where is a report's file stored? → A: In PostgreSQL behind a storage port, at most 10 MB per file (BR-13); object storage returns with the choice of the platform at P5 (roadmap E5).
- Q: What are the API resources? → A: One creation per report type, `POST /v1/recipe-cards` and `POST /v1/bills-of-materials` (201 with the report's metadata and `Location`); shared reads `GET /v1/reports/{reportId}` (metadata) and `GET /v1/reports/{reportId}/file` (download); identifiers are UUIDs.
- Q: Which fields does a recipe card input have? → A: `code`, `name`, `version`, `productType` (leave_on, rinse_off), `approvedAt`, `batchSize` {`value`, `unit` kg}, `phases[]` {`phase`, `name`, `items[]` {`inci`, `tradeName`, `percent`, `massGrams`}}, `allergens[]` {`inci`, `percentInProduct`} at the card level, optional `allergenHeading`; no `documentType`, `locale` or `approvedBy` (a strict schema refuses them).
- Q: Which decimal precision does the input take? → A: `percent` 0–100 with up to 3 decimals, `massGrams` > 0 with up to 2, `percentInProduct` 0–100 with up to 4, `batchSize.value` > 0 with up to 3, `qty` an integer of at least 1, `unitCost`, `lineValue` and `totalValue` 0 or more with up to 2; the report rounds half-up to FR-07's precision.
- Q: Which fields does a bill of materials input have? → A: `configurationId`, `configurationName`, `currency` (ISO 4217), `lines[]` {`partNo`, `description`, `componentType`, `qty`, `unitCost`, `lineValue`}, `totalValue`; no `type`.
- Q: Which text limits apply? → A: Codes and part numbers 1–50 characters; names, INCI, trade names, descriptions and the allergen heading 1–200; at most 200 phases, items, allergens or lines.
- Q: How are template versions numbered? → A: From 1 in the new service (`recipe-card` v1, `bom` v1).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A backend developer builds against one canon (Priority: P1)

A developer of the P4 backend items (US-01..US-04) reads `contracts/openapi.yaml` and
`docs/data-model.md` and finds every operation, schema, status code, role and table the
accepted requirements need, without asking the product owner again.

**Why this priority**: P4 cannot start without the canon and the model (the P3 → P4 gate).

**Independent Test**: The validator accepts the canon, and every FR of E2..E4 is named by an
`x-fr` of an operation or a column's Origin.

**Acceptance Scenarios**:

1. **Given** the canon, **When** the validator runs, **Then** it reports no error.
2. **Given** the canon, **When** each operation is read, **Then** it names its role, its FRs and the P4 item that builds it (`x-planned`).

---

### User Story 2 - A data architect reviews the model (Priority: P2)

A data architect opens the generated package and its two ER diagrams and reviews the tables,
keys, domains and validation rules.

**Why this priority**: the P3 gate asks for a reviewable model; the backend's migrations apply it.

**Independent Test**: The three generators' `--check` pass and both diagrams are readable.

**Acceptance Scenarios**:

1. **Given** `docs/data-model.md`, **When** the generators run with `--check`, **Then** they pass with no ERROR.

---

### User Story 3 - The consistency checks have shared cases (Priority: P3)

The backend runs the same cases for the two consistency checks the product owner named
(shares sum to 100, BOM total equals its lines).

**Why this priority**: the cases fix the error codes consumers map before any code exists.

**Independent Test**: `python3 scripts/ci/check_vectors.py` passes, and each vector is named by an `x-invariants` of the canon.

**Acceptance Scenarios**:

1. **Given** a recipe card input whose shares sum to 99.99, **When** it is checked, **Then** the verdict is invalid with code `shares-not-100`.
2. **Given** a bill of materials input whose total differs from its lines by 0.01, **When** it is checked, **Then** the verdict is invalid with code `total-not-sum-of-lines`.

### Edge Cases

- A CSV report has no pages: `pageCnt` is null.
- An expired report answers its metadata with status `expired` and its file with 410 until its record is deleted one year after expiry; then 404.
- Another consumer's report answers 404, as an unknown one.
- `q.s.`, a decimal comma or a JSON number in a decimal field breaks the pattern: 422 naming the field.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The data model MUST hold the consumer (the user table `consumer`, keyed by client ID), the report with its metadata, its report file until expiry (at most 10 MB, BR-13), and no input data (BR-09).
- **FR-002**: The canon MUST describe the four operations above with roles, Problem Details errors (401, 403, 404, 410, 413, 422, 429) and `x-planned` P4 items, for FR-01..FR-10, FR-12, FR-13, FR-16, FR-18 and FR-19.
- **FR-003**: Every fixed-precision decimal of the canon MUST be a string with a pattern (GR-API-001).
- **FR-004**: The vectors `recipe-card-shares-sum` (BR-10, FR-09) and `bom-total-equals-lines` (BR-11, FR-10) MUST exist and be named by the canon's `x-invariants`.
- **FR-005**: The requirements MUST carry CR-001 with FR-18 and FR-19, and the glossary, domain model, product description and roadmap MUST follow it.

This feature changes these files of `contracts/`: `contracts/openapi.yaml`.

### Key Entities

- **consumer**: a consumer, keyed by the client ID of its application in the identity provider.
- **report**: one generated report, its metadata and lifecycle status.
- **report_file**: the report file, the rendered file of a report until it expires.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: `openapi-spec-validator`, `check_contract.py`, `check_vectors.py` and the three data model `--check` commands pass.
- **SC-002**: Every FR that is not deprecated appears in an operation's `x-fr`, a column's Origin or a roadmap item.
- **SC-003**: The product owner accepts CR-001 and the canon in one decision.

## Assumptions

- The identity provider is not chosen yet; the token URL is a placeholder until P5 (E5).
- Rate limiting (NFR-02), the request size limit (NFR-03) and logging (NFR-05, NFR-06) are behaviour of the backend stack, not of the model; the canon declares their 429 and 413 responses.

## Sources *(mandatory)*

| Source | Reference | Used for |
|---|---|---|
| #9 | T-01, epic E1 #8 | scope of the feature |
| docs/domain-model.md | commit a82a2cf | concepts, relationships, BR-01..BR-12 |
| FR-01..FR-19, NFR-01..NFR-08 | docs/requirements/requirements.md | operations, statuses, limits |
| CR-001 | docs/requirements/changes.md | client credentials and roles |
| SRC-01@v1 | Legacy reports (DocGen 1.x) | file name, page count, metadata read |
| SRC-03@v1 | formula-sheet.sample.json | recipe card input fields |
| SRC-04@v1 | bom.sample.json | bill of materials input fields |
| SRC-05@v1 | WZÓR – karta receptury | template version and generation time on the report |
| SRC-06@v1 | BOM – wzór | total equals lines |
| core GR-AUTH-003, GR-AUTH-004, GR-API-001, GR-DATA | .factory/policies.md | security scheme, roles, decimals, model rules |
