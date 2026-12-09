# Implementation Plan: Create a bill of materials in CSV

**Branch**: `feat/38-bom-csv` | **Date**: 2026-12-09 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/038-bom-csv/spec.md`

## Summary

Build `createBillOfMaterials` (POST /v1/bills-of-materials) in a new slice `app/bills_of_materials/`:
the strict schemas `BillOfMaterialsInput` and `BomLine` on top of T-01's `BomTotal` (so the
endpoint and the vector `bom-total-equals-lines` share one rule), a service that writes the CSV of
FR-06 with template bom v1 and stores the report as the recipe card's service does, and a router
with the role BillOfMaterials.Writer. CSV files are written by the standard library, as ADR-0001
decides; the template version is a file `app/templates/bill_of_materials/v1/bom.toml` holding the
labels, found by the same version lookup as the PDF templates (FR-16). The canon loses its last
`x-planned` marker and goes to 0.4.0. No table, column or migration changes.

## Technical Context

**Language/Version**: Python 3.14 (the stack's), FastAPI, Pydantic 2

**Primary Dependencies**: none new; the standard library's `csv` and `tomllib`

**Storage**: PostgreSQL 16, the existing `report` and `report_file` tables (format `csv`, no page count, BR-07); the input is never stored (BR-09)

**Testing**: pytest – rendering unit tests against the bytes of SRC-06@v1, schema unit tests, `db` end-to-end tests through the API (create, download, metadata, roles, 422s), the invariant vectors, contract gates 1 and 3, the breaking-change check

**Target Platform**: the stack's container image (`api/Dockerfile`)

**Project Type**: web service

**Performance Goals**: 200 lines within NFR-01 (under 3 s; a CSV of 200 lines is a few kilobytes)

**Constraints**: FR-06 and the PO's byte format (UTF-8 without BOM, LF, 7 columns), FR-07, FR-08 (strict input, existing codes), FR-10, FR-16, FR-19, NFR-03, NFR-05

**Scale/Scope**: 1 operation built, 2 schemas, 1 template version, 0 tables, 0 migrations

## Constitution Check

- I Spec-Driven: full path. Pass.
- II Living docs: `docs/structure.md` (the slice, the CSV renderer, template bom v1) and `docs/tech.md` (CSV reports) updated. Pass.
- III Stable IDs: no new ID. Pass.
- IV Sources: the layout and labels follow SRC-06@v1; the deviations are FR-06's template line and the PO's clarifications. Pass.
- V Stages: US-04 of E4 at P4; it removes the last `x-planned` marker, which the P5 gate needs. Pass.
- VI One canon: `contracts/openapi.yaml` only; no draft under `specs/`. Pass.
- VII Core-managed layers: no managed file changes. Pass.
- VIII Decisions: the PO's answers are the spec's Clarifications; ADR-0001 already decides CSV by the standard library, so no new ADR. Pass.

## Decisions

1. **Schemas** (`app/bills_of_materials/schemas.py`), their fields in the canon's order.
   - `BomLine`, strict (`extra="forbid"`): `part_no` (alias `partNo`, 1–50), `description`
     (1–200), `component_type` (alias `componentType`,
     `Literal["handle", "head", "blade_set", "cartridge", "guard"]`), `qty` (`JsonInt`, `ge=1`:
     a JSON integer only, never `"1"`, `1.5` or `true`), `unit_cost` (alias `unitCost`, `Money`),
     `line_value` (alias `lineValue`, `Money`).
   - `BillOfMaterialsInput`, strict: `configuration_id` (alias `configurationId`, 1–50),
     `configuration_name` (alias `configurationName`, 1–200), `currency` (pattern `^[A-Z]{3}$`),
     `lines: list[BomLine]` (1–200), `total_value` (alias `totalValue`, `Money`).
   - The rule of BR-11 becomes one function, a field validator of `total_value` on both T-01's
     `BomTotal` (the vector's type) and `BillOfMaterialsInput` (it runs after `lines`, and only
     when they are valid), so its error points at `/totalValue` with the code
     `total-not-sum-of-lines`; the vector's cases keep passing (`app/invariants.py` unchanged).
     Pydantic's own errors give the existing FR-08 codes through the existing problem mapping.
   - `Money` is a type alias (`type Money = …`), so the API description names it as the canon's
     `components.schemas.Money` (gate 1).
2. **Template bom v1** (`app/templates/bill_of_materials/v1/bom.toml`): the header cells with a
   `{currency}` placeholder, the total label `RAZEM`, the three footer lines
   (`Konfiguracja: {configuration_id} {configuration_name}`, `Wygenerowano: {date}`,
   `Szablon: bom v{version}`) and the Polish labels of the component types (GLOSSARY component
   type). The placeholders are filled with `str.format` on the template's own strings, so a
   consumer's text is only ever a value, never a format. A released version is never edited.
3. **Version lookup.** `TEMPLATES`, `TemplateNotFound` and `current_version()` move from
   `app/rendering/pdf.py` to `app/rendering/versions.py`; `pdf.py` imports them (its names stay,
   so its tests and callers do not change). The CSV renderer uses the same lookup:
   `current_version("bill_of_materials")` is 1.
4. **CSV renderer** (`app/rendering/csv_report.py`), with no knowledge of the bill of materials:
   - `write(rows: list[list[str]], columns: int) -> bytes`: `csv.writer` with `delimiter=";"`,
     `lineterminator="\n"`, `QUOTE_MINIMAL` (quotes exactly the fields with `;`, `"`, CR or LF and
     doubles inner quotes – RFC 4180, PO Q2); each row padded with empty cells to `columns`;
     encoded as UTF-8 without a BOM; every row ends with LF, so the file ends with one.
   - `text(value: str) -> str`: the apostrophe prefix for a cell starting with `=`, `+`, `-`, `@`,
     tab or CR (PO Q3), applied only to the consumer's text cells (part number, description);
     numbers and the label-led footer cells never pass through it.
   - `load(report_type, document) -> Template`: reads `bom.toml` of the current version with
     `tomllib` and returns its labels and version.
5. **Service** (`app/bills_of_materials/service.py`): `rows(bom, template, generated_at)` builds
   the cells in the order of FR-06 – the header, one row per line (`Lp` from 1, part number,
   description, type label, `qty` as an integer, unit cost and line value with
   `formats.decimal_pl(…, 2)`, so no thousands separator), `;;;;;RAZEM;<total>`, then the three
   footer lines; `date` is `generated_at` in Europe/Warsaw as `yyyy-mm-dd` (a new
   `formats.day_iso`). `file_name()` is `<configurationId>.csv` with `[^A-Za-z0-9._-]` → `_`.
6. **Storing a report** is shared: the size check (BR-13, `file-too-large`), the `Report` and
   `ReportFile` rows, the commit and the `report_created` log entry move from the recipe card
   service to `app/reports/creation.py` (`create_report(session, *, report_type, format_code,
   template_version, content, page_cnt, file_name, render_ms)`), which both services call. The
   recipe card's behaviour, codes and logs do not change; its test that lowers the file limit
   patches the new module. The file-name rule (`[^A-Za-z0-9._-]` → `_`) moves there too
   (`safe_file_name`), for both report types.
7. **Router** (`app/bills_of_materials/router.py`): `createBillOfMaterials`, `require_role(
   "BillOfMaterials.Writer")`, `max_body_size=REQUEST_BODY_LIMIT` (NFR-03), responses 201 (with
   `Location`), 401, 403, 413, 422, 429 as the canon; included in `app/routes.py`.
8. **Download.** US-03 already serves `text/csv` for a CSV report with `Content-Disposition`;
   Starlette adds `; charset=utf-8` to a `text/*` media type, which states the PO's encoding. No
   change to the reports slice beyond the shared creation module.
9. **Canon** (`contracts/openapi.yaml`): remove `x-planned: US-04`; `info.version` 0.3.0 → 0.4.0
   (minor: an operation becomes available, nothing changes shape); the description of
   `createBillOfMaterials` names the file's format (CSV of SRC-06@v1, UTF-8, `;`). Not breaking
   (`check_breaking.py`).
10. **Logs and metrics**: `report_created` with the report ID, type `bill_of_materials`, size and
    render time, as the recipe card (NFR-05, NFR-07); never a line, a text or an amount.

## Project Structure

### Documentation (this feature)

```text
specs/038-bom-csv/
├── spec.md
├── plan.md
├── tasks.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
contracts/openapi.yaml                              # x-planned removed, 0.4.0, description
api/app/bills_of_materials/__init__.py              # docstring: the slice US-04 built
api/app/bills_of_materials/schemas.py               # BomLine, BillOfMaterialsInput; BR-11 on totalValue
api/app/bills_of_materials/service.py               # rows, file_name, BillOfMaterialsService
api/app/bills_of_materials/router.py                # createBillOfMaterials
api/app/routes.py                                   # include the router
api/app/reports/creation.py                         # create_report, shared by both services
api/app/recipe_cards/service.py                     # uses create_report
api/app/rendering/versions.py                       # TEMPLATES, TemplateNotFound, current_version
api/app/rendering/pdf.py                            # imports them
api/app/rendering/csv_report.py                     # write, text, load
api/app/rendering/formats.py                        # day_iso
api/app/templates/bill_of_materials/v1/bom.toml     # template bom v1
api/tests/bom_data.py                               # the reference input and builders
api/tests/test_bills_of_materials.py                # schemas, rows, bytes vs SRC-06@v1, quoting, injection
api/tests/test_bills_of_materials_api.py            # db end to end
api/tests/test_recipe_cards_api.py                  # the file limit patched in app.reports.creation
docs/structure.md, docs/tech.md                     # the slice, the CSV renderer, template bom v1
```

**Structure Decision**: one new domain slice; it reuses the report models and repository of
`app/reports/` (every report type shares them, US-03) instead of its own models and repository.

## Complexity Tracking

None.

## Stack fastapi (`api/`)

- **Contract**: `createBillOfMaterials` 201 (Report, `Location`), 401, 403, 413, 422, 429; role BillOfMaterials.Writer; remove `x-planned: US-04`; 0.4.0.
- **Domain slice**: `app/bills_of_materials/` router, service, schemas; models and repository from `app/reports/`.
- **Data**: none (no migration; `schema_compare` unchanged).
- **Upstreams**: none.
- **Invariant vectors**: `bom-total-equals-lines` unchanged, its type now the endpoint's base.
- **Tests**: unit (schemas, rows, bytes, quoting, injection, formats, file name), `db` end to end (create, download bytes and headers, metadata, 401, 403, 404 for another consumer, each 422, no report on failure, 200 lines within 3 s), vectors, gates 1 and 3.
- **Checks**: `uv run ruff check --ignore-noqa .`, `uv run ruff format --check .`, `uv run mypy`, `uv run lint-imports`, `uv run pytest`, `uv run python -m scripts.db_checks`, `uv run python -m scripts.gates all`.
