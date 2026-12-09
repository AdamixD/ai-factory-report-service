# Implementation Plan: Data model and contract 0.x

**Branch**: `feat/9-data-model-contract` | **Date**: 2026-12-09 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/009-data-model-contract/spec.md`

## Summary

Derive the logical model `docs/data-model.md` (three tables) and generate its DDL, package and
diagrams; write the canon `contracts/openapi.yaml` 0.1.0 with four operations planned for
US-02..US-04; write two invariant vectors; record CR-001 and its impact.

## Technical Context

**Language/Version**: Markdown, YAML (OpenAPI 3.1.1), JSON (vectors); Python 3 for two schema types
**Primary Dependencies**: core scripts `scripts/data_model_*.py`, `openapi-spec-validator` 0.9.0
**Storage**: PostgreSQL 16 (generated DDL only; migrations come with P4)
**Testing**: the checks of SC-001
**Target Platform**: N/A (documents)
**Project Type**: web-service contract and model
**Performance Goals**: N/A
**Constraints**: GR-DATA, GR-API-001, GR-AUTH-003, GR-AUTH-004
**Scale/Scope**: 3 tables (consumer, report, report_file), 4 operations, 2 vectors

## Constitution Check

- I Spec-Driven: full path on `feat/9-data-model-contract` with spec, plan and tasks. Pass.
- II Specs are history: `docs/` (data model, domain model, glossary, product, roadmap, requirements) updated in this pull request. Pass.
- III Stable identifiers: CR-001, FR-18, FR-19 from `scripts/next_id.py`; BR-01 and BR-02 kept as dropped. Pass.
- IV Sources are evidence: every column and schema cites an FR, a BR or a source. Pass.
- V Stages and gates: P3 item T-01 of `docs/roadmap.md`. Pass.
- VI One API canon: `contracts/openapi.yaml` only; no draft elsewhere. Pass.

## Project Structure

### Documentation (this feature)

```text
specs/009-data-model-contract/
├── spec.md
├── plan.md
├── tasks.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
docs/data-model.md
docs/data-model-domains.csv          # product domain Count (_cnt)
docs/data-model-abbreviations.csv    # cnt = Count
docs/generated/schema.sql            # generated
docs/generated/data-model/           # generated: 11 CSV, model.json, 2 SVG
contracts/openapi.yaml
tests/vectors/recipe-card-shares-sum.json
tests/vectors/bom-total-equals-lines.json
.factory/factory.yaml                # data-model: block
api/app/recipe_cards/schemas.py      # IngredientShares (BR-10)
api/app/bills_of_materials/schemas.py  # BomTotal (BR-11)
api/app/invariants.py                # registry entries of both vectors
api/app/core/db.py                   # USER_TABLE = consumer (the model's user table)
```

**Structure Decision**: documents, plus the two schema types of the vectors in `api/app/`; the rest of the backend comes with E2..E4.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| GR-DATA-018 (SHOULD): a binary in the database | the product owner chose PostgreSQL for files up to 10 MB until the platform is chosen (BR-13; recorded in `docs/data-model.md`) | object storage needs a platform that is not chosen yet (E5) |
| GR-DATA-019 WARN: line crossings in the physical diagram | the generated audit relationships of three tables to `app_user` cross | pinning cannot remove crossings of three audit lines per table; the diagram stays readable |

## Stack fastapi (`api/`)

- **Contract**: no operation is built; the four operations carry `x-planned` (US-02, US-03,
  US-04) and the backend builds them in E2..E4.
- **Domain slice**: only the schema types the two invariant vectors need, so the backend's
  vector runner (`api/tests/test_invariants.py`, CI `API test`) passes: `IngredientShares` in
  `api/app/recipe_cards/schemas.py` (BR-10) and `BomTotal` in
  `api/app/bills_of_materials/schemas.py` (BR-11), registered in `api/app/invariants.py`;
  `USER_TABLE` in `api/app/core/db.py` follows the model's user table `consumer`.
  US-02 and US-04 complete these slices.
- **Data**: no migration yet; `scripts/schema_compare.py` passes a model ahead of the code before
  P5, and the first P4 story writes the baseline migration from `docs/generated/schema.sql`.
- **Upstreams**: none.
- **Tests**: the vector cases run in `api/tests/test_invariants.py` (9 cases).
- **Checks**: `uv run ruff check --ignore-noqa .`, `uv run ruff format --check .`, `uv run mypy`,
  `uv run lint-imports`, `uv run pytest -m "not db"` in `api/`.
