# Feature Specification: Accept and print the optional recipe card fields

**Feature Branch**: `feat/29-optional-card-fields`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "US-05 (#29, epic E3 #16): the recipe card input accepts four optional, additive fields – rawMaterialCode per item, approverName, deviations[] and supersededBy – and the card prints them when sent, so that formula-maker can print its full recipe card (its US-14). An input without them is accepted and laid out as before (CR-002, FR-20)."

## Clarifications

### Session 2026-12-09 (feature grilling with the product owner, PO 2026-12-09; earlier the maintainer through the product owner: Q5 "A – approverName w karcie")

- Q: What is the shape of the raw material code and where does the card print it? → A: An optional text of 1–50 characters on each composition item. The composition table gets a column "Kod surowca" between "Nazwa handlowa" and "% w/w" only when at least one item carries a code; an item without one has an empty cell; with no code at all the table is laid out as before.
- Q: What is the shape of the approver's name and where does the card print it? → A: An optional text of 1–200 characters. The approval line reads "Zatwierdził: <name> ........ (podpis)": the name is printed and room for the signature is kept; without it the line is as before. The approval date stays in the header only.
- Q: What is one deviation? → A: An object of two required texts, `subject` (1–200 characters) and `description` (1–500 characters); the input carries 0–50 of them; an omitted list, null or an empty list means no deviations. For formula-maker a deviation is the head of R&D's consent for one formula version to exceed the internal limit of one ingredient, so the subject is usually an ingredient; the service keeps both as generic text and does not check them.
- Q: Where do the deviations print? → A: In a section "Odchylenia", as a table "Dotyczy | Opis", after the allergens and before the approval line, as sent.
- Q: What is the shape of the superseding version and where does the card print it? → A: An optional text of 1–50 characters, the shape of `version`. The header gets a row "Zastąpiona przez | wersja <X>" and a visible banner under the title "Wersja nieaktualna – zastąpiona wersją <X>": a printed card of a superseded version must not be mistaken for the one in force.
- Q: How are null and invalid values handled? → A: Each field may be omitted or sent as null (as `allergenHeading`). An empty text, a text too long, a wrong type or an unknown field is refused with 422 naming the field, with the existing codes of FR-08; there is no new error code and no new invariant vector (no business rule is added).
- Q: Which template version renders the card (FR-16)? → A: A new template version 2 becomes current for every new card, also one without the new fields (laid out then as before, recorded with version 2). Version 1 stays unchanged in the repository; existing reports do not change.
- Q: Which contract version? → A: `contracts/openapi.yaml` goes from 0.2.0 to 0.3.0 (minor: new optional fields, not breaking); the `x-fr` of `createRecipeCard` names FR-20 in place of FR-05.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - formula-maker prints its full recipe card (Priority: P1)

formula-maker sends a recipe card input with raw material codes on its items, the approver's name and the
deviations approved for this formula version, and receives a card that prints each of them.

**Why this priority**: formula-maker's US-14 (its full recipe card) waits for it; it is the reason for CR-002.

**Independent Test**: create a recipe card with all three details and read the text of the PDF.

**Acceptance Scenarios**:

1. **Given** an input whose items all carry a raw material code, **When** the card is created, **Then** the composition table has the column "Kod surowca" between "Nazwa handlowa" and "% w/w" with each item's code.
2. **Given** an input in which only some items carry a code, **When** the card is created, **Then** the column is printed and the items without a code have an empty cell.
3. **Given** an input with an approver's name, **When** the card is created, **Then** the approval line reads "Zatwierdził: <name>", followed by room for the signature and "(podpis)".
4. **Given** an input with two deviations, **When** the card is created, **Then** a section "Odchylenia" after the allergens and before the approval line lists both, in input order, in a table "Dotyczy | Opis", as sent.
5. **Given** any input, **When** the card is created, **Then** the report records template version 2.

---

### User Story 2 - A superseded version cannot be mistaken for the one in force (Priority: P1)

formula-maker prints the card of an older formula version that a newer one replaces and sends the newer version.

**Why this priority**: a printed card of a superseded version used in production is a quality risk; the consumer requires the sheet to say it is no longer in force.

**Independent Test**: create a recipe card with `supersededBy` and read the text of the PDF.

**Acceptance Scenarios**:

1. **Given** an input with `supersededBy` "4", **When** the card is created, **Then** a banner under the title reads "Wersja nieaktualna – zastąpiona wersją 4" and the header has a row "Zastąpiona przez | wersja 4".
2. **Given** an input without `supersededBy`, **When** the card is created, **Then** neither the banner nor the row is printed.

---

### User Story 3 - Consumers that send none of the details see no change (Priority: P1)

blade-maker and every other consumer keep sending the input they send today.

**Why this priority**: the change must not break any consumer (CR-002: additive and non-breaking).

**Independent Test**: create a recipe card from an input with none of the four fields, and one with each sent as null or an empty deviation list.

**Acceptance Scenarios**:

1. **Given** an input with none of the four fields, **When** the card is created, **Then** the answer is 201 and the card is laid out as SRC-05@v1: no "Kod surowca" column, no "Odchylenia" section, no banner or superseding row, and the empty approval line.
2. **Given** an input with each field sent as null and `deviations` as an empty list, **When** the card is created, **Then** the card is laid out the same way.

---

### User Story 4 - Invalid details are refused (Priority: P2)

**Why this priority**: the strict input of FR-08 holds for the new fields as for the others.

**Independent Test**: send inputs with each kind of invalid value and check the problem's `errors[]`.

**Acceptance Scenarios**:

1. **Given** an empty text, or a text one character over its limit, in any of the four fields or in a deviation's `subject` or `description`, **When** the card is requested, **Then** the answer is 422 naming that field and no report is created.
2. **Given** a deviation without `subject` or `description`, or with an unknown field, **When** the card is requested, **Then** the answer is 422 naming that field.
3. **Given** 51 deviations, **When** the card is requested, **Then** the answer is 422 naming `deviations`.
4. **Given** a number in place of a text in any of the fields, **When** the card is requested, **Then** the answer is 422 naming that field.

### Edge Cases

- Texts at their limits (50, 200, 500 characters, 50 deviations) are accepted and printed in full; long texts wrap within their cell and the deviations table continues across pages.
- Texts are printed as sent, with HTML special characters escaped (`<`, `&`), never interpreted.
- A whitespace-only text has length and is accepted as sent; the service does not trim the consumer's text.
- `supersededBy` equal to `version` is accepted and printed: the service does not check the consumer's versioning.
- The deviations are not checked against the composition: a `subject` naming an ingredient the card does not list is printed as sent.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The recipe card input MUST accept, on each composition item, an optional raw material code of 1–50 characters (FR-20).
- **FR-002**: The recipe card input MUST accept an optional approver's name of 1–200 characters, an optional superseding version of 1–50 characters and an optional list of 0–50 deviations, each with a required `subject` of 1–200 and a required `description` of 1–500 characters (FR-20).
- **FR-003**: Each of the four fields MUST be accepted when omitted or null, and the card MUST then be laid out without it (FR-20); an empty deviation list MUST be treated as no deviations.
- **FR-004**: The card MUST print the column "Kod surowca" between "Nazwa handlowa" and "% w/w" when at least one item carries a code, with an empty cell for an item without one, and MUST NOT print the column otherwise.
- **FR-005**: The card MUST print the approver's name on the approval line, keeping room for the signature, when the input carries it; otherwise the line MUST be printed empty as before. The approval date MUST stay in the header only.
- **FR-006**: The card MUST print the section "Odchylenia" with a table "Dotyczy | Opis", one row per deviation in input order, after the allergens and before the approval line, when the input carries at least one deviation, and MUST NOT print it otherwise.
- **FR-007**: The card MUST print the banner "Wersja nieaktualna – zastąpiona wersją <X>" under the title and the header row "Zastąpiona przez | wersja <X>" when the input carries a superseding version, and neither otherwise.
- **FR-008**: An invalid value of a new field MUST be refused with 422, naming the field with the existing codes, and create no report (FR-08).
- **FR-009**: Every new card MUST be rendered with template version 2 and record it; template version 1 and existing reports MUST NOT change (FR-16).
- **FR-010**: The contract MUST describe the four fields as optional properties in version 0.3.0, and `createRecipeCard` MUST trace to FR-20 in place of FR-05.
- **FR-011**: The data model MUST describe and classify the stored report file as possibly holding an employee's personal data (the approver's name) for its 30 days; retention and the database structure MUST NOT change (only the column's comment, which carries its class).
- **FR-012**: The input, including the new fields, MUST NOT be stored or logged (BR-09, NFR-05).

### Key Entities

- **Recipe card input**: one formula version to render, as the consumer computed it; now with an optional approver's name, superseding version and deviations, and an optional raw material code on each composition item. Never stored (BR-09).
- **Deviation**: an approved departure of the formula version from the consumer's own rules, given as a subject and a description; printed as sent, not checked.
- **Report file**: the stored PDF, which may now hold the approver's name until the report expires (30 days).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: formula-maker can print a card with all four details from one request, and each detail it sends appears on the card exactly as sent.
- **SC-002**: An input that a consumer sends today, without the new fields, is accepted unchanged and its card shows no new element.
- **SC-003**: Every invalid value of a new field is refused, and the problem names the field.
- **SC-004**: The contract gates and the breaking-change check pass: the change is reported as not breaking.

## Assumptions

- The three printed labels follow the Polish of SRC-05@v1; no other wording changes.
- A card printed with all the details still fits the reference's page layout; long deviation lists continue on the next page with the footer on each page, as the composition does.
- The new fields need no new role: creating a recipe card stays RecipeCard.Writer (FR-19).
- No metric or log changes: logs carry metadata only (NFR-05).

## Sources *(mandatory)*

| Source | Reference | Used for |
|---|---|---|
| #29 | US-05, epic E3 #16 | scope, decisions already made |
| CR-002 | docs/requirements/changes.md (accepted, #33) | the four fields, their impact |
| FR-20 | docs/requirements/requirements.md (accepted 2026-12-09) | the layout with the optional details |
| FR-08, FR-16, FR-19, NFR-05 | docs/requirements/requirements.md | strict input, template versions, role, no contents stored |
| SRC-05@v1 | docs/sources/SRC-05-recipe-card-reference/v1 | the reference layout and its Polish labels |
| docs/GLOSSARY.md | approver, deviation, raw material code, superseding version | terms |
| docs/product.md | Constraints, Data | the approver's name in a stored file for 30 days |
| docs/data-model.md | report_file.file_bin | its description and classification |
| contracts/openapi.yaml | 0.2.0, RecipeCardInput, createRecipeCard | the fields' contract |
| US-02 | specs/017-recipe-card-pdf/ (#23) | the card, its template v1 and its validation |
