---
description: "Tasks of US-02: create a recipe card in PDF, with authentication, roles and the request limit"
---

# Tasks: Create a recipe card in PDF

**Input**: `specs/017-recipe-card-pdf/` (spec.md, plan.md)

## Phase 1: Setup

- [x] T001 Add weasyprint and jinja2 to api/pyproject.toml; add the Pango/HarfBuzz runtime and fonts-dejavu-core to the image and to api/system-packages.txt with licences (ADR-0001)
- [x] T002 Write the baseline migration (uv run python -m scripts.baseline_migration) and the models Consumer, Report, ReportFile in api/app/reports/models.py; uv run python -m scripts.db_checks

## Phase 2: Foundational

- [x] T003 [P] contracts/idp.yaml with formula-maker (RecipeCard.Writer, Report.Reader) and blade-maker (BillOfMaterials.Writer, Report.Reader); personas in api/idp/local.json, one without roles
- [x] T004 [P] Request limit in api/app/core/rate_limit.py: 20 per second per token subject, 429 with Retry-After: 1, probes excluded (NFR-02)

## Phase 3: User Story 1 – create the card (P1)

- [x] T005 [US1] RecipeCardInput and its parts in api/app/recipe_cards/schemas.py, named as the canon, strict (FR-08), shares through IngredientShares (FR-09)
- [x] T006 [US1] Template api/app/templates/recipe_card/v1/ (card.html, card.css) as SRC-05@v1 (FR-05, FR-07); PDF adapter api/app/rendering/pdf.py
- [x] T007 [US1] Service api/app/recipe_cards/service.py: render, check ≤ 10 MB (BR-13), file name, store report and file through api/app/reports/repository.py (FR-16, BR-09)
- [x] T008 [US1] Router api/app/recipe_cards/router.py with require_role("RecipeCard.Writer") and problem_responses; include in api/app/routes.py; remove x-planned of createRecipeCard in contracts/openapi.yaml
- [x] T009 [US1] Rendering test against SRC-05@v1's text with SRC-03@v1's data (SC-003); timing test of a 5-page card (SC-002)

## Phase 4: User Stories 2–4

- [x] T010 [P] [US2] Auth tests: 401 without or with an invalid token, 403 for blade-maker and the persona without roles
- [x] T011 [P] [US3] Validation tests: unknown field, JSON number, decimal comma, q.s., shares 99.99 (shares-not-100), body over 1 MB (413)
- [x] T012 [P] [US4] Rate-limit test: the 21st request in one second gets 429, another consumer does not

## Phase 5: Polish

- [x] T013 docs/tech.md (PDF engine, request limit) and docs/structure.md (templates directory)
- [ ] T014 Run the checks of plan.md and the image smoke
  Blocked by contract gate 3 (ST202 on the shares invariant): fixed in core, AdamixD/ai-factory-core#403 (v0.3.4), no product workaround (product owner, 2026-12-09); every other check passes.

## Dependencies

T001, T002 → T005..T008; T003, T004 → T010, T012; T006 → T009; T008 → T009..T012 → T013 → T014.
