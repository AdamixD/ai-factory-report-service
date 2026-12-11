# Contract rules (`contracts/openapi.yaml`)

`contracts/openapi.yaml` is the product's only API canon (core ADR-0024, core NFR-09): a
feature's draft lives in `specs/<feature>/contracts/` and the same pull request
updates the canon. CI `Contract` checks the location, the update and validity.

| Rule | Detail | Checked by |
|---|---|---|
| Version | `openapi: 3.1.x`; every change of the canon bumps `info.version`, read by what a client sees (table below): `0.x.y` until the backend is accepted, `x` for a breaking change and `y` for any other; from `1.0.0` (core ADR-0039) major for a breaking change, minor for an addition, patch for a change no request or response shows | CI (validator); review (the version part) |
| Self-contained | every `$ref` is local (`#/components/...`); never `http://` or `https://` | CI (`Contract`) |
| Resources | one path per table with `Exposed: yes` in the data model: `/<plural>` (list, create) and `/<plural>/{id}` (read, update, delete), only the operations a FR or the prototype uses | review |
| Names | paths in kebab-case plurals, properties in camelCase, schema names in PascalCase; all are GLOSSARY terms in English | review |
| Schemas | in `components/schemas`, one per entity (`Formula`) plus input schemas where they differ (`FormulaInput`); every nested object is a named component too (`Phase`, not an inline object), because a backend class has a name; types, formats, `required`, `minimum`/`maximum`, `maxLength`, `pattern` from the data model's domains and constraints, `enum` from its validation rules | review; contract gate 1 with a backend |
| Nullable | a nullable value is `type: [<type>, "null"]`; a nullable object is `anyOf: [{$ref: "#/components/schemas/<Name>"}, {type: "null"}]` (a `oneOf` or the other order is equal for gate 1) | review; gate 1 |
| Parameters | a path parameter is declared once, on the path item or on each operation (equal for gate 1); its schema is the identifier's (`string`, `format: uuid`) | review; gate 1 |
| Identifiers | `id` as `string`, `format: uuid`, `readOnly: true`, holding the table's public identifier `<table>_uid`; a reference to another resource is `<parent>Id`, named after the foreign key `<parent>_key` (a role kept: `leadTechnicianAppUserId`), holding that resource's public identifier; every other property is its column's name in camelCase; never the name of a `_key` column, in snake or camel case (GR-DATA-013) | CI (`Contract`: the `_key` names); review |
| Decimals | a fixed-precision value is `type: string` with a `pattern` that fixes its digits and decimal places (for 0–100 with up to three places `^(100(\.0{1,3})?\|[0-9]{1,2}(\.[0-9]{1,3})?)$`), optionally `format: decimal` (core ADR-0051); never `type: number` with `multipleOf`; money waits for the API policy | review |
| Invariants | the schema or property that enforces an invariant names it in `x-invariants: [<invariant>]`, written as a flow list on one line; a rule over stored state (a number unique among the stored rows, a transition from a stored status), which no schema of the request holds, is named on the operation itself, and the operation refuses it with 409 whose problem `code` is the vector's `errorCode`; every `tests/vectors/<invariant>.json` is named at least once and every name has its file (core FR-29) | CI (`Contract`, `check_vectors.py`); gate 3 (the 409 of an operation's `x-invariants`) |
| Preconditions | a 409 that refuses a request over stored state that no vector over the request's input can express (the version is not a draft, a referenced row is unknown or inactive) is listed by its problem `code` in `x-preconditions: [<code>, …]` on the operation itself, a flow list of kebab-case codes on one line, beside its `x-invariants` if it has any; a rule that maps an input to valid or invalid keeps its vector and `x-invariants`, never a precondition; an operation that declares either list answers a 409 to a valid request only with one of their codes (core #486) | review (the form, and that no vector could express the code); gate 3 (the 409 of an operation's `x-invariants` or `x-preconditions`) |
| Errors | `4xx` and `5xx` as RFC 9457 Problem Details (`application/problem+json`) with core's `Problem` and `ProblemError` schemas below, unchanged; an `errors[]` entry has `pointer` (JSON Pointer to the field), `code` and `detail`, and its `code` is the `errorCode` of the invariant's vector, so the client maps codes to its messages. A body that is not well-formed JSON (a syntax error, bytes that are not UTF-8) gets one status in every operation: 422 by default, or 400 when the product's canon declares 400 for it (with the `fastapi` stack, `MALFORMED_BODY_STATUS` in `api/app/core/problems.py` then says 400); its problem has one `errors[]` entry with `pointer` `""` and `code` `json_invalid`. Every operation with a path or query parameter lists `422` with `Problem`, because the parameter's schema (an identifier's `format: uuid`, an integer's limits, an enumeration, a required parameter) is validated before the operation runs; a parameter's `errors[]` entry has `pointer` `/<parameter name>`, the name the canon gives it (`/itemId`). That status and 413 (a body over the request body limit) are default responses of every operation that takes a body, like 500 of every operation: an operation lists them only when the canon names them there (core T-30) | review; gate 1 |
| Security | one scheme, `oauth2` (`type: oauth2`, a `clientCredentials` flow whose `tokenUrl` is the identity provider's token endpoint); its `scopes` are the application roles `<Object>.<Role>` with a description each, and every operation names its one role: `security: [{oauth2: [Item.Reader]}]` (GR-AUTH-004, core ADR-0045); no other scheme | review; gate 1 checks every role with a backend |
| Planned | with a backend stack, an operation the backend does not build yet carries `x-planned: <item>` (`US-<nn>` or `T-<nn>` of the roadmap): contract gates 1 and 3 leave it out until the item's pull request builds it and removes the marker; none remains at stage P5 (core T-29) | gates 1 and 3 |
| Lists | paginate with `limit` and `cursor` query parameters when a FR mentions volume; otherwise return an array | review |
| Operations | `operationId` in camelCase (`listFormulas`), a `summary`, and `tags` per area | review |
| Traceability | `x-fr: [FR-02]` on each operation; `description` of a schema names its table in `docs/data-model.md` | review |

The version part of a change (core T-57):

| Change | `0.x.y` | from `1.0.0` |
|---|---|---|
| breaking: an operation, path, response, field, parameter or enumeration value removed or renamed; a request field or parameter newly required; a type, format or limit narrowed; a status, media type or role changed; a new refusal of input accepted before (a new invariant, also when only `x-invariants` shows it, or a new `x-preconditions` code for a refusal the operation did not answer) | `x` | major |
| addition: an operation, an optional request field or parameter, a response field | `y` | minor |
| no request or response changes: a `description`, `summary` or example, `x-fr`, an `x-invariants` that names a rule the operation already refused, an `x-preconditions` code the operation already answered, a response status the operation already answered (the 422 of a parameter added to an older canon) | `y` | patch |

Core's error schemas, as the `fastapi` stack's `app/core/problems.py` exports them:

```yaml
Problem:
  type: object
  required: [type, title, status]
  properties:
    type: {type: string}
    title: {type: string}
    status: {type: integer}
    detail: {type: [string, "null"]}
    code: {type: [string, "null"]}
    errors:
      type: [array, "null"]
      items: {$ref: "#/components/schemas/ProblemError"}
    trace_id: {type: [string, "null"]}
ProblemError:
  type: object
  required: [pointer, code, detail]
  properties:
    pointer: {type: string}
    code: {type: string}
    detail: {type: string}
```

Validate with
`uvx --from 'openapi-spec-validator==0.9.0' openapi-spec-validator contracts/openapi.yaml`
(OpenAPI 3.1, JSON Schema 2020-12) and `python3 scripts/ci/check_vectors.py`. Validation proves the document is
well-formed; rules marked review are checked in the pull request review.
