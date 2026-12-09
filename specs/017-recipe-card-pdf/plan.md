# Implementation Plan: Create a recipe card in PDF, with authentication, roles and the request limit

**Branch**: `feat/17-recipe-card-pdf` | **Date**: 2026-12-09 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/017-recipe-card-pdf/spec.md`

## Summary

Build `POST /v1/recipe-cards` on the fastapi stack: the baseline migration and the models of
`consumer`, `report` and `report_file`; the recipe card slice (schemas, service, repository,
router) that validates the input, renders the PDF with WeasyPrint from template recipe-card v1
(ADR-0001, accepted) and stores the report and its file; the identity provider manifest and local
personas; a per-consumer request limit. Remove the operation's `x-planned` marker.

## Technical Context

**Language/Version**: Python 3.14 (the stack's), FastAPI, Pydantic 2, SQLAlchemy 2, Alembic
**Primary Dependencies**: WeasyPrint and Jinja2 (new, ADR-0001); DejaVu Sans fonts in the image
**Storage**: PostgreSQL 16; the file in `report_file.file_bin` (BR-13, ≤ 10 MB)
**Testing**: pytest (service, repository with `db`, rules), the vector runner, contract gates 1 and 3, the database checks
**Target Platform**: the stack's container image (`api/Dockerfile`)
**Project Type**: web service
**Performance Goals**: p95 < 3 s for up to 5 pages (NFR-01)
**Constraints**: GR-AUTH-003/004, GR-API-001, GR-ERR, GR-LOG, NFR-05 (no contents in logs)
**Scale/Scope**: 1 operation, 3 tables, 1 template

## Constitution Check

- I Spec-Driven: full path. Pass.
- II Living docs: `docs/tech.md` gets the PDF engine and the request limit; `docs/structure.md` the templates directory. Pass.
- III Stable IDs: ADR-0001 from `next_id.py`. Pass.
- IV Sources: the layout cites SRC-05@v1; the test data SRC-03@v1. Pass.
- V Stages: US-02 of E3 at P4. Pass.
- VI One canon: only the `x-planned` marker of `createRecipeCard` changes; `contracts/idp.yaml` is the identity manifest, not an OpenAPI document. Pass.

## Project Structure

### Documentation (this feature)

```text
specs/017-recipe-card-pdf/
├── spec.md
├── plan.md
├── tasks.md
└── checklists/requirements.md
```

### Source Code (repository root)

```text
contracts/openapi.yaml                    # remove x-planned of createRecipeCard; info.version 0.1.1
contracts/idp.yaml                        # new: applications formula-maker, blade-maker; roles
api/idp/local.json                        # personas formula-maker, blade-maker, no-roles
api/migrations/versions/0001_baseline.py  # scripts.baseline_migration
api/app/reports/models.py                 # Consumer, Report, ReportFile (typed models of schema.sql)
api/app/reports/repository.py             # insert report and file
api/app/reports/schemas.py                # Report, the 201 response built from the row
api/app/limits.py                         # request body (NFR-03) and report file (BR-13) limits
api/app/recipe_cards/schemas.py           # RecipeCardInput and its parts; IngredientShares (exists)
api/app/recipe_cards/service.py           # validation beyond the schema, render, store (DomainError codes)
api/app/recipe_cards/router.py            # POST /v1/recipe-cards, require_role("RecipeCard.Writer")
api/app/rendering/pdf.py                  # WeasyPrint adapter; template lookup by version
api/app/rendering/formats.py              # Polish number, date and Europe/Warsaw time filters
api/app/templates/recipe_card/v1/         # card.html, card.css (DejaVu Sans)
api/app/core/rate_limit.py                # product module: fixed 1-second window per subject
api/app/core/settings.py                  # RATE_LIMIT_PER_SECOND (default 20; api/.env.example)
api/app/main.py                           # the limiter on app.state
api/app/routes.py                         # include the router
api/tests/contract/overrides.py           # gate 3 only: a limit its request burst never reaches
api/system-packages.txt                   # Pango, HarfBuzz, fonts-dejavu-core with licences
api/pyproject.toml                        # weasyprint, jinja2, tzdata; pypdf (dev, reads PDFs in tests)
api/licence-exceptions.toml               # pyphen (MPL-1.1), imported by WeasyPrint
docs/tech.md, docs/structure.md           # engine, templates, request limit
```

**Structure Decision**: `app/reports/` holds the shared tables (US-03 and US-04 reuse them);
`app/recipe_cards/` the creation slice.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| In-memory request counters | one instance until E5 (product owner) | a shared store needs the platform |

## Stack fastapi (`api/`)

- **Contract**: `POST /v1/recipe-cards`, `createRecipeCard`; 201 (Report, `Location`), 401, 403, 413, 422, 429; role RecipeCard.Writer; remove `x-planned: US-02`.
- **Domain slice**: `app/recipe_cards/` (router, schemas, service) plus `app/reports/` (models, repository); the router included in `app/routes.py`.
- **Data**: baseline migration from `docs/generated/schema.sql` (`uv run python -m scripts.baseline_migration`); models of all three tables.
- **Upstreams**: none.
- **Tests**: service tests (validation, file name, formats), repository tests (`db`), a rendering test against SRC-05@v1's text, auth tests (401/403 by persona), the rate-limit test, the vector runner, the gates.
- **Checks**: `uv run ruff check --ignore-noqa .`, `uv run mypy`, `uv run lint-imports`, `uv run pytest`, `uv run python -m scripts.db_checks`, `uv run python -m scripts.gates all`.
