# Implementation Plan: Accept and print the optional recipe card fields

**Branch**: `feat/29-optional-card-fields` | **Date**: 2026-12-09 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/029-optional-card-fields/spec.md`

## Summary

Extend `RecipeCardInput` with four optional properties – `rawMaterialCode` on `PhaseItem`,
`approverName`, `supersededBy` and `deviations` (a new schema `Deviation` of `subject` and
`description`) – in the canon (0.3.0, `x-fr` FR-20 in place of FR-05) and in the Pydantic schemas,
under the same strict validation (FR-08). Add template version 2 of the recipe card, which prints
each detail when sent and lays a card without them out as version 1; version 2 becomes current
for every new card (FR-16), version 1 stays unchanged. The data model's `report_file.file_bin`
is reclassified and redescribed as possibly holding the approver's name (a description-only
model change, no schema change), and the docstring of `app/recipe_cards/__init__.py` names FR-20.

## Technical Context

**Language/Version**: Python 3.14 (the stack's), FastAPI, Pydantic 2, Jinja2, WeasyPrint
**Primary Dependencies**: none new
**Storage**: PostgreSQL 16; the input is never stored (BR-09); one migration changes a column comment only
**Testing**: pytest (schema unit tests, rendering tests with the PDF text through pypdf, `db` end-to-end through the API), contract gates 1 and 3, the breaking-change check
**Target Platform**: the stack's container image (`api/Dockerfile`)
**Project Type**: web service
**Performance Goals**: a full card (50 deviations, codes on 200 items) renders within the existing limits (10 MB file, 1 MB request)
**Constraints**: FR-08 (strict input, existing codes), FR-16 (template versions), NFR-05 (no contents in logs), BR-09 (input not stored)
**Scale/Scope**: 1 operation changed (request body only), 1 new schema, 1 template version, 0 tables, 1 comment

## Constitution Check

- I Spec-Driven: full path. Pass.
- II Living docs: `docs/data-model.md` (file_bin), `docs/structure.md` (template v2), the generated files regenerated. Pass.
- III Stable IDs: no new ID. Pass.
- IV Sources: the labels follow SRC-05@v1; the fields cite CR-002 and FR-20. Pass.
- V Stages: US-05 of E3 at P4. Pass.
- VI One canon: `contracts/openapi.yaml` only; no draft under `specs/`. Pass.

## Decisions

1. **Schemas.** `PhaseItem.raw_material_code: str | None` (alias `rawMaterialCode`, 1–50);
   `RecipeCardInput.approver_name: str | None` (1–200), `superseded_by: str | None` (1–50),
   `deviations: list[Deviation] | None` (0–50, `Deviation` strict with `subject` 1–200 and
   `description` 1–500, both required). All default to `None`. Pydantic's own errors give the
   existing FR-08 codes (`string_too_short`, `string_too_long`, `too_long`, `missing`,
   `extra_forbidden`, `string_type`) through the existing problem mapping; no new code.
2. **Canon.** The same four properties, typed `[string, "null"]` / `[array, "null"]` as
   `allergenHeading` is, with `minLength`/`maxLength`/`maxItems`; `Deviation` with
   `additionalProperties: false`. `info.version` 0.3.0; `createRecipeCard` `x-fr` FR-05 → FR-20.
   Adding optional properties is not breaking (`check_breaking.py`); the change goes through
   af-derive-model as a P4 contract change.
3. **Template v2** (`app/templates/recipe_card/v2/card.html`, `card.css`): a copy of v1 with
   - a banner `<p class="superseded">Wersja nieaktualna – zastąpiona wersją X</p>` under the
     `h1` and a header row "Zastąpiona przez | wersja X" when `superseded_by` is set;
   - a column "Kod surowca" between "Nazwa handlowa" and "% w/w" (header, every item row, the
     total row's empty cell) when any item has a code; the context gives `has_codes`;
   - a section "Odchylenia" with a table "Dotyczy | Opis" after the allergens when `deviations`
     is non-empty;
   - the approval line `Zatwierdził: <name> ........ (podpis)` when `approver_name` is set,
     else v1's line;
   - the CSS comment naming version 2, a bordered banner, the deviations table like the
     allergens table at full width, rows that do not split across pages.
   v1 stays byte for byte; `current_version()` picks v2 for every new card.
4. **Context.** `context()` adds `has_codes` (any item with a code) and `deviations` (the list or
   `[]`); everything else is read from `card` in the template. Autoescaping prints every text as
   sent.
5. **Data model.** `report_file.file_bin`: Class `personal` (the stricter class once the file can
   name a person – GR-DATA-015 allows one class; its definition keeps that the file is also a
   business secret), definition adds "and the approver's name when the consumer sends it
   (CR-002), personal data of an employee kept for the report's 30 days". Regenerate `schema.sql`
   and the package: only the column's `COMMENT ON` changes (it carries the class). A migration
   `0002_file_bin_personal` sets the same comment, so the database catalogue shows the class too
   (`schema_compare` does not compare comments; the migration keeps them equal anyway).
6. **No logs change**: the input stays out of every log entry (NFR-05); `report_created` keeps its
   metadata fields.

## Project Structure

### Documentation (this feature)

```text
specs/029-optional-card-fields/
├── spec.md
├── plan.md
├── tasks.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
contracts/openapi.yaml                       # four optional properties, Deviation, 0.3.0, x-fr FR-20
api/app/recipe_cards/schemas.py              # PhaseItem.raw_material_code, Deviation, three RecipeCardInput fields
api/app/recipe_cards/service.py              # context(): has_codes, deviations
api/app/recipe_cards/__init__.py             # docstring FR-05 → FR-20
api/app/templates/recipe_card/v2/card.html   # template version 2
api/app/templates/recipe_card/v2/card.css
api/tests/recipe_card_data.py                # a full card with every detail
api/tests/test_recipe_cards.py               # v2 layout with and without details, escaping, long lists
api/tests/test_recipe_cards_api.py           # 201 with the details, 422 per invalid value, version 2 recorded
api/migrations/versions/0002_file_bin_personal.py  # the column comment of report_file.file_bin
docs/data-model.md                           # report_file.file_bin class and definition
docs/generated/schema.sql, data-model/       # regenerated (the comment only)
docs/structure.md                            # template v2
```

**Structure Decision**: the recipe card slice keeps its structure; a template version is a new
folder beside v1 (ADR-0001).

## Complexity Tracking

None.

## Stack fastapi (`api/`)

- **Contract**: `createRecipeCard` request body only; responses unchanged (201, 401, 403, 413, 422, 429); role RecipeCard.Writer.
- **Domain slice**: `app/recipe_cards/` schemas, service context, templates.
- **Data**: migration 0002 changes the comment of `report_file.file_bin`; no column, key or data changes.
- **Upstreams**: none.
- **Tests**: rendering unit tests (pypdf text) for each detail, its absence and null/empty; schema tests for each limit; `db` end-to-end through the API; gates 1 and 3; `check_breaking.py` reports nothing breaking.
- **Checks**: `uv run ruff check --ignore-noqa .`, `uv run ruff format --check .`, `uv run mypy`, `uv run lint-imports`, `uv run pytest`, `uv run python -m scripts.db_checks`, `uv run python -m scripts.gates all`.
