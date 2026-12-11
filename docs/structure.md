# Structure

> Created by `factory init` from ai-factory-core; owned by this product from now
> on. Each stack lives in its own directory and adds a `## Stack <name>` section
> below (ai-factory-core ADR-0024).

```text
<product>/
├── AGENTS.md            instructions for agents (CLAUDE.md = @AGENTS.md, generated)
├── docs/                living state: product, tech, structure, requirements, ADRs, sources
│   ├── sources/         source materials as versioned evidence (only through af-intake)
│   ├── requirements/    requirements register (FR/NFR); changes.md – change requests CR-NNN
│   ├── adr/             decisions of this product
│   ├── GLOSSARY.md      terms and their source terms; domain-model.md – conceptual model (af-grilling)
│   ├── roadmap.md       stage, gate and plan (only through af-roadmap; CI Roadmap)
│   ├── ux/acceptance/   prototype acceptance records prototype-vN.md (af-prototype)
│   ├── data-model.md    logical relational model (af-derive-model)
│   └── generated/       schema.sql – PostgreSQL DDL, data-model/ – the erwin export package and model.json,
│                        both generated from data-model.md (never edited; CI Data model)
├── contracts/           openapi.yaml – the only canon of the API (from the data-model step)
├── tests/vectors/       invariant vectors <invariant>.json, shared by every stack (README.md;
│                        CI Contract)
├── specs/               feature history, one directory per feature (never changed after merge)
├── .specify/            Spec Kit at the pin with core's extension, presets and bundles
│                        (never edited by hand), except memory/constitution.md: the
│                        product's constitution (amend with /speckit-constitution)
├── .factory/            profile (factory.yaml), Spec Kit pin, schemas/ (the invariant
│                        vector format, managed); in UI products the
│                        organisation tokens design/DESIGN.md and design/tokens/ and the
│                        UI catalogue lock ui.lock.json (managed by ai-factory-core)
├── .claude/             generated rules and skills, settings (managed)
├── .github/             workflows (managed), pull request template, issue forms
│                        (User Story, Bug, Task; core ADR-0040)
├── scripts/             CI checks, merge train, hooks (managed)
└── <stack directory>/   one per stack (for example web/), described below
```

## Rules
- Shared files stay at the root: `docs/`, `contracts/`, `tests/vectors/`, `specs/`. A stack never
  writes outside its directory except its managed workflow.
- `specs/<feature>/contracts/` is the feature's draft of an API change; the same
  pull request updates `contracts/openapi.yaml`, which stays the only canon
  (OpenAPI 3.1, `info.version` 0.x until the backend is accepted, no remote
  `$ref`). CI `Contract` enforces it and validates the canon.
- Files in `docs/` that a skill writes (roadmap, glossary, domain and data model,
  acceptance records) are created by that skill in its format; they have no
  template. `docs/generated/` holds only generated files: change their source and
  regenerate them.
- Managed files (`.github/workflows/`, `scripts/`, `.claude/settings.json`,
  `.factory/design/`, `.factory/schemas/`) change only in ai-factory-core.
- Binaries live in plain git; source materials are limited to 25 MB per file
  (CI `Sources`); no Git LFS.

## Stack fastapi (`api/`)

```text
api/
├── pyproject.toml, uv.lock, .python-version   dependencies (exact), ruff, mypy, import-linter, pytest
├── compose.yaml             PostgreSQL 16 and the local issuer for development and tests; profile app:
│                            the image's migrate and app services (managed by ai-factory-core)
├── Dockerfile, Dockerfile.dockerignore   the image, built from the repository root (managed)
├── system-packages.txt      the product's Debian packages for the image and CI, each with licence and reason
├── alembic.ini, migrations/ Alembic; versions/0001_baseline.py is the frozen copy of schema.sql
├── .env.example             placeholders; .env is git-ignored
├── app/
│   ├── main.py              create_app(): problems, body limit, trace middleware, /health, /ready, router v1
│   ├── routes.py            v1 = APIRouter("/v1") with the principal; include each domain router
│   ├── authz.py             authorize(principal, action, resource): per-object rules, deny by default
│   ├── invariants.py        INVARIANTS: the registry of the invariant vectors (one entry per
│   │                        tests/vectors/<invariant>.json of the product root)
│   ├── core/                settings (the environment; oidc reads only OIDC_*), logging, problems,
│   │                        db (engine, session, Base, AUDIT_PREFIX, USER_TABLE), auth and oidc (managed:
│   │                        tokens, roles, introspection), oidc_client (managed: client credentials,
│   │                        delegated tokens), audit (managed: the audit columns from the caller),
│   │                        upstream (managed: the client factory), adapters (fail-fast source records), migrations,
│   │                        decimals (DecimalString, Percent3), jsontypes (managed: request field
│   │                        types Moment, Uuid, JsonInt, JsonBool), invariants (pydantic_check),
│   │                        readiness (managed: /ready, the database and the migration state),
│   │                        rate_limit (the product's: 20 requests per second per consumer, NFR-02,
│   │                        counted in request_limit's shared table), blob (the product's: the
│   │                        container of report files in Azure Blob Storage, T-03)
│   ├── integrations/<name>/ the client of one upstream of contracts/upstreams.yaml
│   ├── limits.py            limits of the requirements: the request body (NFR-03), the report file (BR-13)
│   ├── rendering/           versions.py (the current template version of a report type), pdf.py
│   │                        (WeasyPrint adapter, no URL fetching), csv_report.py (CSV by the standard
│   │                        library in the byte format of SRC-06@v1), formats.py (Polish numbers,
│   │                        dates, Europe/Warsaw)
│   ├── templates/<report type>/v<n>/   versioned templates (recipe_card/v1: card.html,
│   │                        card.css, the layout of SRC-05@v1; v2, current: with the optional
│   │                        details of FR-20; bill_of_materials/v1, current: bom.toml, the labels of
│   │                        SRC-06@v1); a released version is never edited
│   ├── request_limit/       the request limit's counts every API replica shares (ADR-0003): models
│   │                        (request_cnt, unlogged), repository (one upsert per call, the purge's delete)
│   ├── reports/             GET /v1/reports/{reportId} and its file: router, service, repository
│   │                        (also the queue: claim, timeouts, purge), schemas (Report), retention
│   │                        (a report's state at a moment: time bound, expiry, record deletion;
│   │                        BR-08, BR-15), creation (accepting a report, recording its rendering)
│   │                        and the models (consumer, report, report_file, report_input) every
│   │                        report type shares
│   ├── generation/          service.py: one step of the render worker (timeouts, claim, render,
│   │                        outcome; ADR-0002); no router and no table of its own
│   ├── recipe_cards/        POST /v1/recipe-cards: router, service (accept, render), schemas (RecipeCardInput)
│   ├── bills_of_materials/  POST /v1/bills-of-materials: router, service (accept, render), schemas
│   │                        (BillOfMaterialsInput)
│   └── <domain>/            router.py → service.py → repository.py, schemas.py (Pydantic,
│                            named like the canon's schemas), models.py (SQLAlchemy)
├── idp/local.json           personas of the local OIDC issuer (service idp of compose.yaml); the
│                            product's IdP manifest is contracts/idp.yaml at the root
├── licence-exceptions.toml  hand-reviewed licence exceptions (the product's; read by scripts/check_licenses)
├── scripts/                 check_licenses, gates and schema_compare (managed: the contract gates and
│                            the schema comparison), baseline_migration (and the system user's seed),
│                            db_checks, dev_token (a persona's token from the local issuer); managed:
│                            serve (the production server), migrate (the migration step),
│                            image_smoke, system_packages, http_probe; the product's purge_reports
│                            (timeouts and report retention, run by the platform's scheduler from
│                            E5) and render_worker (the worker process that renders queued reports,
│                            ADR-0002)
└── tests/
    ├── conftest.py          app, client, database (a throwaway database migrated to head)
    ├── vectors.py           the runner of the invariant vectors (test_vector_runner.py proves it)
    ├── test_invariants.py   the product's vectors against app/invariants.py, one test per case
    ├── contract/            gate 3 (managed); overrides.py: the product's fakes of upstreams
    └── rules/               one test per MUST rule, named with its ID, with fixtures
```

- **One domain slice.** A feature adds `app/<domain>/` with the five modules and includes its
  router in `app/routes.py`. The router validates and maps; the service holds the rules and
  the transaction (through `AuditedSession`, which fills the audit columns); the repository is the
  only place with queries; models never leave the service and schemas never reach the repository.
  A schema names its fields after the columns with the canon's camelCase names as aliases, and a
  response is built from the row: `id` from `<table>_uid`, a reference `<parent>Id` from the
  parent's `_uid`, never a surrogate key (ai-factory-core ADR-0068).
- **The canon first.** Operations, schemas, statuses and roles come from `contracts/openapi.yaml`;
  Pydantic class names equal the canon's schema names. An operation marked `x-planned: <item>`
  is built by that roadmap item, whose pull request removes the marker (ai-factory-core T-29). When a gate says the code differs,
  fix the code, not the canon; the canon changes only with its feature's spec
  (ai-factory-core ADR-0050).
- **Fixed-precision decimals** are strings with a pattern in the canon and a named `Decimal`
  type in the schemas that accepts only strings (ai-factory-core ADR-0051): `Percent3` for a
  percent with three decimals, `DecimalString(<pattern>)` for another precision.
- **Invariant vectors.** Every `tests/vectors/<invariant>.json` at the product root has an entry
  in `app/invariants.py` that wraps the schema type the endpoint uses with `pydantic_check` and
  maps Pydantic error types to the vector's error codes; the rule lives in the type, the cases
  only in the vector file, and no test asserts a message (ai-factory-core FR-29, ADR-0016).
- **Migrations.** `uv run alembic revision --autogenerate -m "<change>"`, then correct the file
  by hand so the result still equals `docs/generated/schema.sql`. After production a type
  change runs as expand/contract: add the new column, write both and backfill, switch reads,
  drop the old column in a later release; a narrowing change starts with
  `require_fits(connection, "<count of rows that would not fit>")` (ADR-0039).
- **Source data** from files or upstreams enters through a `SourceRecord` type and
  `parse_source`: a payload that does not match is logged and rejected, never coerced.
