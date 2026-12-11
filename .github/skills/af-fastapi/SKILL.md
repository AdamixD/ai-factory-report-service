---
name: af-fastapi
description: "Build or change the backend in api/ of a product with the fastapi stack: a domain slice (router, service, repository, schemas, models) for operations of contracts/openapi.yaml, migrations equal to docs/generated/schema.sql, an upstream client, a registry entry for an invariant vector, and fixing a failed contract gate, schema comparison or rule check. Use when writing or changing backend code, an endpoint, a table or migration, a call to another system, settings or logs in a fastapi product."
metadata:
  author: ai-factory-core
  scope: "stack:fastapi"
---

# af-fastapi

The backend is hand-written FastAPI measured against the design-first canon
`contracts/openapi.yaml` (core ADR-0050) and the data model `docs/data-model.md` with its
generated `docs/generated/schema.sql` (core ADR-0038, core ADR-0039, core ADR-0055). Checks, not prose,
hold the rules: ruff runs with `--ignore-noqa` (no comment switches a rule off), mypy strict,
import-linter layers, `tests/rules/` (one test per `MUST` rule, named with its ID), the database
checks and three contract gates. The gates (`scripts/gates.py`, `scripts/schema_compare.py`,
`tests/contract/`) come from core: managed, never edit them. Read `docs/tech.md` and
`docs/structure.md`, section "Stack fastapi", before the first change.

## From the contract to the backend (P3 → P4)

The canon and the data model land at P3, before any backend code (`af-derive-model`); the backend
follows over the P4 stories, each pull request green (core T-29):
- At P3 every operation of the canon carries `x-planned: <item>`, the P4 roadmap item that builds
  it: gates 1 and 3 leave it out, and the schema comparison passes with a notice while there is no
  migration and no model table.
- The first P4 story that touches the database writes the baseline migration and a model for every
  table of `schema.sql` (the database checks compare all of them), then its own operations.
- Each story removes the `x-planned` marker of every operation it builds, in the same pull request:
  gate 1 fails on a planned operation the application exposes. A change of the canon's text goes
  through the feature's spec as always (CI `Contract`).
- At P5 no marker remains: the gates and the schema comparison fail on one (`af-roadmap` checks it
  at the P4 → P5 gate).

## Build a domain slice

1. **Start from the canon.** Find the operations in `contracts/openapi.yaml`: method, path,
   `operationId`, request and response schemas, error statuses, the role (`security`), and the
   `x-planned` item of the ones this story builds. A missing or wrong operation is
   a change of the canon through its feature's spec (`af-derive-model`), never an edit to make
   the code pass. Done when you can list every status each operation returns.
2. **Models and migration.** Tables come from `docs/data-model.md` (the data model convention,
   core ADR-0068). Write typed SQLAlchemy models in `api/app/<domain>/models.py` with the column
   names, types and constraint and index names of `schema.sql`: each column's type is its domain's
   ("Domains and keys"). The first migration is `uv run python -m scripts.baseline_migration` (the
   frozen `schema.sql` and the seeded system user); later ones
   `uv run alembic revision --autogenerate -m "<change>"`, corrected by hand. Done when
   `uv run python -m scripts.db_checks` passes (one head, models equal the migrations, Squawk, the
   migrations equal `schema.sql`, identity and comments included: a change of only a comment in
   `schema.sql` gets a migration with the `COMMENT ON` statements the comparison prints,
   core ADR-0093).
3. **Repository** (`repository.py`): the only module with queries; models in, models out. A
   relationship a query must not load is `raiseload(Model.relation)`; never `noload()`, which
   SQLAlchemy 2.1 deprecates (the warning is an error in the tests) and which answers `None`
   for related rows.
4. **Service** (`service.py`): a class taking the audited session (`AuditedSession` of
   `app.core.audit`) as a dependency, holding the rules, the transaction and every refusal as
   `DomainError(code, detail[, status])`. It never writes an audit column: the session fills them
   from the caller ("Audit columns").
5. **Schemas and router** (`schemas.py`, `router.py`): Pydantic classes named exactly like the
   canon's schemas, fields named after their columns with the canon's camelCase name as `alias`
   ("API names"); the router validates and maps only, declares every error status with
   `problem_responses(...)` (401 and 403 included), declares on each operation the role it
   requires with `require_role("<Object>.<Role>")`, and is included in `api/app/routes.py`
   (under `/v1`, behind `current_principal`). Per-object rules go to `authorize()` in
   `api/app/authz.py`, which the service calls ("Authentication and roles"). Done when
   `uv run python -m scripts.gates all` passes.
6. **Tests.** Service tests without a database; repository and end-to-end tests marked `db`
   (PostgreSQL from `api/compose.yaml`; never SQLite). A field the canon marks `x-invariants`
   gets its registry entry ("Invariant vectors"). Done when `uv run pytest` passes.

## Incorrect / Correct

**The router never touches the database** (import-linter):

```python
# Incorrect – router.py
from sqlalchemy.orm import Session
from app.core.db import get_session
@router.get("/{itemId}")
def get_item(item_id: uuid.UUID, session: Annotated[Session, Depends(get_session)]) -> Item: ...
# Correct – the service takes the audited session
class ItemService:
    def __init__(self, session: AuditedSession) -> None:
        self.session = session
Service = Annotated[ItemService, Depends()]
@router.get("/{itemId}", operation_id="getItem", responses=problem_responses(401, 403, 404, 422))
def get_item(item_id: Annotated[uuid.UUID, Path(alias="itemId")], service: Service, ...) -> Item:
    return Item.from_row(service.get(item_id, principal))
```

**Schemas apart from models; no SQLModel** (ruff `TID251`, core ADR-0052):

```python
# Incorrect
from sqlmodel import SQLModel, Field
class Item(SQLModel, table=True): ...
# Correct – models.py and schemas.py
class Item(Base):
    __tablename__ = "item"
    item_key: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    item_uid: Mapped[uuid.UUID] = mapped_column(Uuid, server_default=func.gen_random_uuid())
class Item(BaseModel):
    model_config = ConfigDict(serialize_by_alias=True, validate_by_name=True)
    id: uuid.UUID = Field(alias="id", json_schema_extra={"readOnly": True})
```

**Domains and keys** (core ADR-0068). A column's type is its domain's, never a narrower one:

| Domain (suffix) | PostgreSQL | SQLAlchemy |
|---|---|---|
| Surrogate Key (`_key`) | `bigint`, identity on an independent table's key | `BigInteger, Identity(always=True), primary_key=True`; a foreign key `BigInteger, ForeignKey(..., name="fk_<parent>_<child>")` |
| Public Identifier (`_uid`) | `uuid DEFAULT gen_random_uuid()` | `Uuid, server_default=func.gen_random_uuid()` |
| Hash Key, Sequence Number | `bigint` | `BigInteger` |
| Identifier, Entity Number, Code, Name, Description, Value | `varchar(n)` | `String(n)` (100, 200, 20, 200, 4000, 4000) |
| Text | `text` | `Text` |
| Flag | `boolean` | `Boolean` |
| Quantity, Percent, Ratio / Factor, Amount | `numeric(38,18)` | `Numeric(38, 18)`; the API's pattern limits the decimals (`Percent3`) |
| Date, Timestamp | `date`, `timestamptz` | `Date`, `DateTime(timezone=True)`; audit timestamps `server_default=func.now()` |
| Structure (`_json`) | `jsonb` | `postgresql.JSONB` |
| Binary (`_bin`) | `bytea` | `LargeBinary` |

Every alternate key is a `UniqueConstraint(..., name="ak<n>_<table>")`, every inversion-entry index
an `Index("if<n>_<table>", ...)`, every check a `CheckConstraint(..., name="ck_<table>_<column>")`.

**API names** (core ADR-0068, GR-DATA-013): the canon names a resource's public identifier `id`
(`<table>_uid`), a reference `<parent>Id` (the parent's `_uid`, named after the foreign key
`<parent>_key`) and every other column by its name in camelCase; a surrogate key never reaches
the API. The canon's schemas are validation schemas (`separate_input_output_schemas=False`), so a
response is built from the row, not validated from its attributes; a reference's public
identifier comes through a relationship.

```python
# Incorrect
class Item(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    item_key: int
    category_key: int
# Correct
class Item(BaseModel):
    model_config = ConfigDict(serialize_by_alias=True, validate_by_name=True)
    id: uuid.UUID = Field(alias="id", json_schema_extra={"readOnly": True})
    category_id: uuid.UUID = Field(alias="categoryId")
    item_name: str = Field(alias="itemName")
    @classmethod
    def from_row(cls, row: models.Item) -> Item:
        return cls(id=row.item_uid, category_id=row.category.category_uid, item_name=row.item_name)
```

A request names a reference by its public identifier; the service looks up the key
(`select(Category.category_key).where(Category.category_uid == data.category_id)`) and answers 404
when there is none.

**Audit columns** (core US-32; GR-DATA-006). `app/core/audit.py` comes from core (managed: never edit
it). A service takes `AuditedSession`; on flush the session sets `<prefix>_create_by_<user>_key` and
`<prefix>_update_by_<user>_key` on a new row and the update user and `<prefix>_update_ts` on a changed
one, from the caller's row of the user table (`app_user`, created on the caller's first write by the
system user). A job writes through `system_session(session)`. The stamp runs on flush, so a bulk
`update()` or `delete()` statement (`session.execute(update(Item)…)`) bypasses it: a change of
audited rows loads them and sets their attributes through the unit of work, also in a job. The
baseline migration seeds the system
user (key 1, subject `system`); a token with that subject is refused (403). The user table has
`subject_id` under a unique key of its own (AK1), and every other column but its key and the audit
columns is nullable or has a default; the baseline migration refuses it otherwise. A product
whose `data-model.audit-prefix` or `user-table` differs sets `AUDIT_PREFIX` and `USER_TABLE` in
`app/core/db.py`. A product whose baseline ran before the convention never edits it: a later
migration adds the user table and the audit columns by expand/contract (core ADR-0039) and seeds
the system user with the statements `scripts/baseline_migration.py`'s `seed_statement` writes
(`INSERT … OVERRIDING SYSTEM VALUE VALUES (1, 'system', 1, 1)` and the `setval` after it).

```python
# Incorrect
item = Item(item_name=data.item_name, audit_create_by_app_user_key=1)
session.execute(update(Report).where(Report.expiry_ts <= now).values(report_status_code="expired"))
# Correct – the session fills the audit columns
item = Item(category_key=category_key, item_name=data.item_name, share_pct=data.share_pct)
for report in session.scalars(select(Report).where(Report.expiry_ts <= now)):
    report.report_status_code = "expired"   # stamped on flush, under system_session in a job
```

**Decimals are strings with a pattern** (GR-API-001, core ADR-0051): a percent with up to three
decimals is `Percent3`; another precision declares its own type with `DecimalString` and the
canon's pattern.

```python
# Incorrect
share: float
# Correct
from app.core.decimals import Percent3
share: Percent3
Amount = Annotated[Decimal, DecimalString(r"^[0-9]{1,10}(\.[0-9]{1,2})?$")]
```

**A scalar the canon names** (`components.schemas.Money`, referenced as `$ref`) is a PEP 695
`type` alias with the canon's name: Pydantic exports it under `$defs` and refers to it, while a
plain `Annotated` alias is inlined into every field, and gate 1 reports the canon's schema as
removed. A scalar the canon writes inline stays a plain alias, as `Percent3`.

```python
# Incorrect – inlined; gate 1: components.schemas.Money removed
Money = Annotated[Decimal, DecimalString(MONEY_PATTERN)]
# Correct
type Money = Annotated[Decimal, DecimalString(MONEY_PATTERN)]
unit_cost: Money = Field(alias="unitCost")
```

**Optional fields are nullable in the canon** (`type: [string, "null"]`), `str | None` in the
schema; required ones have no default and no `...`. A closed set of values that may be null is
`Literal["kg", "l", "pcs"] | None` – no `json_schema_extra`; gate 1 reads `null` as one of the
values, as the canon's `enum` lists it.

**Request fields take the JSON types** of `app.core.jsontypes` (managed, core T-29): FastAPI
validates a body in Pydantic's lax mode, which turns `"1"` or `true` into an integer, a number into
a date-time or a date, a date-time into a date and 32 hex digits into a UUID; the canon refuses
them, and gate 3's negative data finds it. `JsonDate` is the canon's `format: date` (core T-56).
Constraints go on the field, so the export keeps `minimum`:

```python
# Incorrect
due: datetime
valid_from: date
copies: Annotated[int, Field(ge=1)]
# Correct
from app.core.jsontypes import JsonBool, JsonDate, JsonInt, Moment, Uuid
due_ts: Moment = Field(alias="dueTs")
valid_from_dt: JsonDate = Field(alias="validFromDt")
category_id: Uuid = Field(alias="categoryId")
copies: JsonInt = Field(ge=1)
urgent: JsonBool
```

**A union the canon names** (`oneOf` with a `discriminator`) is a `RootModel` named like the
canon's schema – the one place for a `RootModel`. With one member today, Python has no union to
write, so the class forces the canon's form and keeps the member's component:

```python
# Incorrect – exports Report as SalesReport's fields, not the canon's oneOf
Report = SalesReport
# Correct – two or more members
class Report(RootModel[Annotated[SalesReport | AuditReport, Field(discriminator="report_type")]]): ...
# Correct – one member until the second arrives (an additive change then)
class Report(RootModel[SalesReport]):
    @classmethod
    def __get_pydantic_json_schema__(cls, schema: CoreSchema, handler: GetJsonSchemaHandler) -> JsonSchemaValue:
        member = {"$ref": handler(schema)["$ref"]}
        mapping = {"sales": member["$ref"]}
        return {"oneOf": [member], "discriminator": {"propertyName": "reportType", "mapping": mapping}}
```

**Errors are problems with stable codes** (GR-ERR-001..004):

```python
# Incorrect
except IntegrityError:
    return JSONResponse({"error": "duplicate"}, status_code=400)
# Correct
if repository.name_taken(self.session, data.name):
    raise DomainError("item-name-taken", "An item with this name exists.")
```

**Configuration only through `Settings`** (GR-SEC-001): never `os.environ` outside
`app/core/settings.py`; secrets are `SecretStr`.

**Logs are events** (GR-LOG-001..003):

```python
# Incorrect
print(f"created {item.id} for {user.email}")
# Correct
logger.info("item_created", extra={"item_uid": str(item.item_uid)})
```

**Other systems only through the upstream factory** (GR-AUTH-001, GR-AUTH-002, GR-AUTH-007, GR-AUTH-008):

```python
# Incorrect
import httpx
httpx.get(f"{os.environ['RATES_URL']}/rates", headers={"X-Api-Key": key})
# Correct – an entry in contracts/upstreams.yaml, a client in app/integrations/rates/
with upstream.client("rates") as client:
    rates = parse_source("rates", RatesRecord, client.get("/rates").json())
```

`basic` and `api-key` only for `in-idp: false`. An upstream in the identity provider uses an
OIDC mode with its `audience` (and optional `scope`), never secrets in its entry:
`oidc-client-credentials` without a user (`upstream.client("ledger")`), `oidc-delegated` with
one – pass the caller's principal and the factory exchanges its token for one issued to the
upstream (on-behalf-of or RFC 8693, by profile):

```python
# Incorrect – forwards the caller's token (GR-AUTH-007)
client.get("/reports/1", headers={"Authorization": request.headers["Authorization"]})
# Correct
with upstream.client("reports", on_behalf_of=principal) as client:
    report = client.get("/reports/1").json()
```

Never read `principal.inbound_token` or the `Authorization` header in application code. The
service has one client at the identity provider with `private_key_jwt` (GR-AUTH-008):
`OIDC_CLIENT_ID`, `OIDC_CLIENT_KEY` (a one-line private JWK or a PEM, from a secret store) and
`OIDC_CLIENT_KEY_ID`; a development key: `uv run python -m scripts.dev_token --new-client-key .env` (it never prints
the private key).
Tests replace the token source with the in-process issuer:
`monkeypatch.setattr(oidc_client, "token_source", lambda: issuer.token_source(issuer.client()))`.
Never add an inbound Basic or API-key scheme (GR-AUTH-003). Map an upstream's answers only to the
statuses the canon lists for the operation (its 404 to the canon's 404); never invent one such as
502 – a failure the canon does not name stays a 500 until the canon names it (core ADR-0063,
proposed; core US-24, issue #246).
Gate 3 needs a fake of the upstream: override the integration's dependency in the product's
`tests/contract/overrides.py` (`def apply(app: FastAPI) -> None`, called by the managed
`tests/contract/conftest.py`), never set real URLs or secrets there.

**A request limit and gate 3** (core T-56): gate 3 sends every case with one token, so a product's
own limit per consumer answers most of them 429 and leaves the operations unexercised. Raise the
limit in `tests/contract/overrides.py`: that lifts it only for gate 3's client (the application the
gate builds), so a test of the product's own must still prove the limit and its 429, or the limit
has no test at all. Never turn the limit off in `Settings` or the code for the gates.

```python
# Correct – tests/contract/overrides.py
def apply(app: FastAPI) -> None:
    app.state.rate_limiter = RateLimiter(1_000_000)   # gate 3 only; tests/test_rate_limit.py proves the 429
```

**Authentication and roles** (GR-AUTH-004, GR-AUTH-005, GR-AUTH-006; core ADR-0045). `app/core/auth.py`
and `app/core/oidc.py` come from core (managed: never edit them). Every `/v1` operation needs a
role named `<Object>.<Role>` with a noun for the role: `Report.Reader`, `Report.Writer`,
`Item.Author` – read from the token's roles claim for users and applications (client
credentials) alike; scopes never grant a role. The canon's `oauth2` scheme lists the roles as its
scopes and each operation names its role (`security: [{oauth2: [Report.Writer]}]`); `require_role`
exports the same, so gate 1 checks every operation's role. Read the caller through `Principal`,
never a provider claim such as `oid` or an identity-provider SDK: `subject`, `roles`, `scopes`,
`client`, `issuer` and the user's display name `name` (core T-56; `None` for client credentials or
a token without the claim, so store it nullable, and never log it).

```python
# Incorrect
@router.post("", dependencies=[require_role("reports:write")])
def create(claims: dict = Depends(token_claims)) -> Report: owner, owner_name = claims["oid"], claims["name"]
# Correct
@router.post("", dependencies=[require_role("Report.Writer")])
def create(body: ReportCreate, service: Service, principal: Annotated[Principal, Depends(current_principal)]) -> Report:
    return Report.model_validate(service.create(body, owner=principal.subject, owner_name=principal.name))
```

Per-object rules (ownership, state, four-eyes) live in `authorize(principal, action, resource)`
of `app/authz.py`, deny by default, each rule with a unit test; the service calls
`ensure(principal, action, obj)` before it returns or changes the object (403). Locally the
service `idp` of `compose.yaml` issues tokens for the personas of `api/idp/local.json`:
`uv run python -m scripts.dev_token viewer`. The personas are the product's own (the template's
are examples): give each user a `name`, and keep at least one persona with a role of the API, which
the managed `tests/test_oidc_smoke.py` takes (a user before an application, never `OIDC_CLIENT_ID`). Tests issue tokens in process
(`tests/oidc_issuer.py`: `app.dependency_overrides[get_validator] = issuer.validator`,
`headers=issuer.bearer(roles=["Item.Reader"])`). Nothing turns authentication off.
A provider that issues reference tokens (profiles `ping`, `local-ping`) is validated by
introspection: `OIDC_TOKEN_MODE=introspection` with the client identity above.

**The IdP manifest** `contracts/idp.yaml` (core US-27, schema `.factory/schemas/idp.schema.json`)
tells the identity team what the product needs: `application` (`name`, `audience`), every role a
`/v1` operation requires (`name`, `description`, `members: [users, applications]`), delegated
`scopes`, `redirect-uris` and `client` (`authentication: private_key_jwt`, `key-ids`). Add a role
there in the same change that first requires it; `tests/test_idp_manifest.py` fails otherwise. The
services it calls are the OIDC upstreams of `contracts/upstreams.yaml`; do not repeat them.

**After production, change a type by expand/contract** (core ADR-0039): add the new column, write
both and backfill, switch reads, drop the old column in a later release. A narrowing change
starts with `require_fits(connection, "SELECT count(*) FROM item WHERE length(item_name) > 50")`.

## Invariant vectors

A business rule that maps an input to valid or invalid has a vector file
`tests/vectors/<invariant>.json` at the product root, named by the canon's `x-invariants`
(core FR-29, core ADR-0016). `uv run pytest` runs every file against the registry `app/invariants.py`
and fails on a file without an entry, an entry without a file, or a case that disagrees. A file
whose invariant only planned operations (`x-planned`) reach is skipped until then (core #395):
the pull request that removes the marker of the first such operation adds the entry. An
invariant that no operation reaches still needs its entry. A product made before core v0.3.3 has
the older runner, a template file that sync never writes: take `api/tests/vectors.py` and
`api/tests/test_invariants.py` from the template of that release.

- One entry per vector file. It wraps the schema type the endpoint itself uses, with
  `pydantic_check` and a map from Pydantic error types to the vector's `errorCode`s; the rule
  never lives in the registry.
- A rule across fields whose vector has a type of its own (only the fields the rule reads) is one
  function bound to the checked field with `field_validator("<field>")(rule)` on both that type
  and the endpoint's schema. The endpoint's schema never subclasses the vector's type: inherited
  fields come first, so the exported schema and the order of `errors[]` leave the canon's.
- Assert codes, never messages; the cases live only in the vector file, never copied into a
  test. A wrong case is fixed in the vector file through its feature's spec, not in the check.
- A rule of the request alone (`x-invariants` on a schema or property) is refused with 422 and
  the vector's `errorCode` in `errors[].code`; a rule over stored state (`x-invariants` on the
  operation) with `DomainError(<errorCode>, detail)`, a 409 whose problem `code` is the vector's
  `errorCode`. Gate 3 checks both (core #403, #447). A precondition over stored state that no
  vector describes (the version is not a draft) is `DomainError(<code>, detail)` too, with a code
  the operation lists in `x-preconditions`; on an operation that declares `x-invariants` or
  `x-preconditions`, gate 3 fails a 409 with any code neither names (core #486).

```python
# Incorrect – a subclass puts lines and total_value before configuration_id
class BillOfMaterialsInput(BomTotal):
    configuration_id: str = Field(alias="configurationId")
# Correct – one rule, bound on both types; the field reads the fields declared before it
def total_equals_lines(total: Decimal, info: ValidationInfo) -> Decimal:
    lines = info.data.get("lines")   # absent when the lines themselves are invalid
    if lines is not None and sum((line.line_value for line in lines), Decimal(0)) != total:
        raise PydanticCustomError("total-not-sum-of-lines", "the total is not the sum of the lines")
    return total
class BomTotal(BaseModel):
    lines: list[BomLineValue]
    total_value: Money = Field(alias="totalValue")
    _total = field_validator("total_value")(total_equals_lines)
class BillOfMaterialsInput(BaseModel):
    configuration_id: str = Field(alias="configurationId")
    lines: list[BomLine]
    total_value: Money = Field(alias="totalValue")
    _total = field_validator("total_value")(total_equals_lines)
```

```python
# Incorrect – a second copy of the rule, and a message
"discount": lambda value: Valid() if re.match(r"^\d+$", str(value)) else Invalid("must be a number"),
# Correct – app/invariants.py
INVARIANTS: dict[str, Check] = {
    "share": pydantic_check(
        TypeAdapter(Percent3),
        {"decimal_string_pattern": "share-format", "decimal_string_type": "share-type"},
    ),
}
```

## The image, the server, migrations and readiness

The service ships as one image (core US-26, core ADR-0075); the image, the server, the migration step,
readiness and the image smoke are managed by core: never edit `api/Dockerfile`,
`api/Dockerfile.dockerignore`, `scripts/serve.py`, `scripts/migrate.py`,
`app/core/readiness.py` or `scripts/image_smoke.py`.
- A library the code loads from the operating system (WeasyPrint's Pango and HarfBuzz, a font) goes
  into `api/system-packages.txt` as `<package>  # <licence> – <reason>`, so the image and the CI test
  jobs install it; never `apt-get` in a workflow or a changed `Dockerfile`. On macOS, Homebrew and
  `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib` in the shell.
- A new setting the service needs is a `Settings` field read from the environment; the image never
  holds a `.env` file, and the platform sets the variables.
- Migrations run as their own step (`python -m scripts.migrate`), never from `create_app`, a
  startup hook or a request; write each one so the previous release keeps working (expand/contract,
  core ADR-0039), because its replicas stay ready while the step runs.
- `/ready` checks the database and the migration state only; never add the identity provider or an
  upstream to it (an outage would take every replica out at once). `/health` stays without
  dependencies.
- Never add a request body limit to the server or a proxy below `MAX_BODY_SIZE` (core T-30).

```bash
docker build -f Dockerfile -t api:local ..   # in api/; the context is the repository root
uv run python -m scripts.image_smoke --image api:local
docker compose -f compose.yaml --profile app up --build   # db, migrate, then app on APP_PORT (8000)
```

## Files in Azure Blob Storage (opt-in)

Binary content larger than about a megabyte lives outside the row (GR-DATA-018). For Azure Blob
Storage, the product locks `azure-storage-blob` (MIT; `uv add azure-storage-blob==<version>`)
and writes its own client in `app/core/` (core ships no Blob adapter, core T-74). The lock is the
opt-in: the CI job `API database` then starts the emulator `azurite` of the managed
`compose.yaml` (profile `blob`) and sets `BLOB_CONNECTION_STRING=UseDevelopmentStorage=true` for
the tests marked `db`. Settings read from the environment (GR-SEC-001), with
`blob_connection_string` a `SecretStr`: `BLOB_CONNECTION_STRING` locally and in CI only (refused
in production, like a local OIDC profile), `BLOB_ACCOUNT_URL` for production, `BLOB_CONTAINER`.
The production credential (the platform's managed identity) is not wired yet: it comes with core
US-31, and until then `azure.identity` stays banned (GR-AUTH-006), so do not add
`DefaultAzureCredential`. `UseDevelopmentStorage=true` always means port 10000; with another
`BLOB_PORT`, set an explicit connection string for the emulator's documented account in `.env`.
Tests marked `db` create a throwaway container and delete it, as they do with the database.

```bash
docker compose -f compose.yaml up -d --wait db idp azurite   # in api/; the emulator on BLOB_PORT (10000)
docker compose -f compose.yaml --profile blob down           # a plain `down` leaves azurite running
```

## When a gate fails

| Check | What it means | Fix |
|---|---|---|
| gate 1 (structure) | the exported schema differs from the canon | the schema class, field, status, role or `problem_responses` – not the canon |
| gate 1: "is planned … but the application exposes it" | the story built a planned operation | remove its `x-planned` marker in the same pull request (a change of `contracts/` named in the spec) |
| gate 1: "role … not a scope", "scope … no operation requires it" (GR-AUTH-004) | `require_role` and the canon's `oauth2` scopes disagree | the role in the code; a new role is a canon change through its feature's spec |
| "stage P5: … is still planned", schema comparison at P5 | an operation or the migrations never arrived | build it, or remove it from the canon through a spec |
| gate 2 (breaking) | the canon breaks its 1.0.0+ version | an additive change, or a new major served beside the old one (a decision) |
| gate 3 (behaviour) | Schemathesis found a response the canon does not allow | the code path that returned it |
| gate 3: `ST202 Schema-valid request rejected` with a 422 | a valid body was refused; gate 3 accepts a 422 only for an invariant the request body names in `x-invariants`, with every `errors[].code` an `errorCode` of its vector (core #403) | the code path: raise the rule as a Pydantic error whose type is the vector's `errorCode` (for a rule across fields, a field validator of the checked field, "Invariant vectors"); never weaken the gate or the canon |
| gate 3: `409 with … ; the operation declares …, so a 409 must carry …` (its `x-invariants`, its `x-preconditions` or both) | an operation that names a rule over stored state in its own `x-invariants`, or lists preconditions in `x-preconditions`, refused with a code neither names, or with no problem `code` (core #447, #486) | the code path: `raise DomainError(<the vector's errorCode or the listed code>, detail)` (409); a precondition the canon does not list yet (a refusal over stored state no vector can express) is added to the operation's `x-preconditions` through the feature's spec, as is a change of the rule's vector |
| canon check (CI `Contract`) | `contracts/` changed and no spec of the pull request names it | name it in the spec, or revert the canon change |
| schema comparison | the migrations do not produce `schema.sql`, its comments included | the migration (for comments: the printed statements in `op.execute`), or the model through `af-derive-model` |
| `tests/rules` | a `MUST` rule is broken | the code; never weaken the test or the configuration |
| `AuditError` | an audited row was flushed with no caller bound, the system user is missing, or the user table has a `NOT NULL` column the helper cannot fill | take `AuditedSession` (or `system_session` in a job); the baseline migration; the model through `af-derive-model` |
| canon check GR-DATA-013 (CI `Contract`) | the canon names a surrogate key | the canon, through its feature's spec: `id` or `<parent>Id` |
| `tests/test_invariants.py` | a vector file lacks its registry entry (or the reverse), or a case got another verdict or code | the entry, or the schema type it wraps; never the vector file to make it pass |

After two failed attempts at the same gate, stop and ask the maintainer (core ADR-0050); do not
try a third variant on your own. Text with a NUL character is already a 422 (`app.core.problems`,
`text_invalid`): PostgreSQL refuses it, so gate 3 generates no `\x00` in strings (core #447); a
gate 3 failure on `text_invalid` means a product override turned that generation back on.
A body that is not well-formed JSON gets `MALFORMED_BODY_STATUS` (`app.core.problems`): 422, or
400 when the canon declares 400 for it; change the constant, never `tests/rules/test_error_rules.py`.
An oversize body is a 413 problem (`problems.BodyLimit`, core T-30).

## From FastAPI's own skill (FastAPI 0.165.2, `fastapi/.agents/skills/fastapi`, MIT)

Absorbed parts models may not know (core ADR-0052); the rest of upstream's advice that
conflicts with this stack (SQLModel, Asyncer, FastAPI Cloud) does not apply.

- Endpoints and dependencies are `def` unless every call inside is truly async; blocking code
  in `async def` stalls the event loop.
- Use `Annotated` for parameters and dependencies; no `...` defaults; one HTTP operation per
  function; declare the return type instead of `response_model` when it is the same.
- No Pydantic `RootModel`: use `Annotated[list[int], Field(min_length=1), Body()]`.
- Limit request bodies in the application (core T-30): the application's limit is
  `MAX_BODY_SIZE` (`Settings.max_body_size`, 10 MiB by default), enforced by `problems.BodyLimit`
  in `create_app`; a router or an operation may set its own `max_body_size`. Never pass
  `max_body_size` to `FastAPI(...)`: its limiter answers in plain text outside the middleware that
  makes every 413 a problem (GR-ERR-003 fails). A server or proxy in front may only have a higher
  limit, so the application always answers.
- Stream with `EventSourceResponse` and `ServerSentEvent` (SSE) or `StreamingResponse`; FastAPI
  emits native OpenTelemetry traces when `FASTAPI_OTEL_AUTO_CONFIGURE=true`.
