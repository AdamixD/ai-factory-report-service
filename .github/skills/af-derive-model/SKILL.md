---
name: af-derive-model
description: "Derive the logical data model docs/data-model.md, the generated DDL docs/generated/schema.sql, the generated model package docs/generated/data-model/ and the first API contract contracts/openapi.yaml (0.x) from the domain model, the accepted prototype or the source materials (stage P3), and change them later (P3–P5) when a column, type, key or relationship changes. Use when the product reaches P3, when asked for the data model, the database schema or the API contract, or when a field's type, precision, length or enumeration must change after P3."
metadata:
  author: ai-factory-core
  scope: "kind:product"
---

# af-derive-model

This skill owns the product's logical data model (core FR-28, core FR-42, core ADR-0025,
core ADR-0038, core ADR-0039, core ADR-0068): **derive**, never invent. Every table, column, path
and schema traces to a GLOSSARY term, an FR, a business rule, a prototype schema or
a source.

```text
docs/domain-model.md ─┐
web/src/domain/*.ts ──┼─> docs/data-model.md ─┬─> docs/generated/schema.sql (generated)
docs/sources/ (no UI)                          ├─> docs/generated/data-model/ (11 CSV + model.json + 2 ER diagrams, generated)
                                               └─> contracts/openapi.yaml (0.x) ─> validator
tests/vectors/*.json ─────────────────────────────> x-invariants in the contract (core FR-29)
```

`docs/data-model.md` stays the source of truth at every stage, in the one data model
convention; `schema.sql` and the package (the erwin Web Portal export and `model.json`) are
generated from it and never edited; its guardrails are GR-DATA (`.factory/policies.md`), and
every finding of the lint names its ID; migrations of the backend stack (P4) apply it, they never define
it. Formats: the conceptual model in `af-grilling`'s `references/domain-model-format.md`,
the logical model in [references/data-model-format.md](references/data-model-format.md),
the contract in [references/contract-rules.md](references/contract-rules.md), the invariant
vectors in `tests/vectors/README.md` (the backend passes them at P4, core ADR-0016).

## Pick the mode

- **Derive**: stage P3, no `docs/data-model.md` yet (the roadmap's derivation task).
- **Change**: stage P3, P4 or P5 and `docs/data-model.md` exists: a column, type,
  precision, length, enumeration, key or relationship changes, or a new source version
  changes a type.

Check the gate first: read `.factory/factory.yaml` and `docs/roadmap.md`.

- Stage before P3: stop, write nothing. Before P3 a type lives in the prototype's schemas
  and changes through `af-prototype` like any prototype change (core ADR-0039); the data
  model comes at P3 (`af-prototype` acceptance, then `af-roadmap`). Name the stage and
  the missing step.
- Derive for a product with a UI (`ui` in `.factory/capabilities.json`, core ADR-0047): an acceptance record `docs/ux/acceptance/prototype-vN.md` must
  exist; use the latest. Otherwise stop and name `af-prototype` acceptance.

## Derive (P3)

1. **Read the inputs.** `docs/GLOSSARY.md`, `docs/domain-model.md`, the FR rows of the
   register; with a UI the Zod schemas in `web/src/domain/` and the mock handlers at
   the accepted commit, with the record's changes requested; without a UI the archived
   sources that describe the API (API collections, sample payloads, partner contracts;
   their `content.md` or originals); the invariant vectors `tests/vectors/*.json` and, with
   a UI, their registry `web/src/domain/invariants.ts`. Done when you know every concept
   the product stores and every rule that already has a vector.
2. **Complete the domain model** in its format: every concept with its system of record
   and whether it is stored, every relationship with both phrases and both cardinalities,
   the business rules `BR-NN`, the lifecycles. A gap (a concept with no attributes, a
   relationship with an unknown cardinality, a limit no FR or source fixes) is a question
   for the maintainer, asked with your recommendation before writing. Done when no gap is
   open.
3. **Start the feature.** The data model and the contract land in one pull request on
   the full Spec Kit path, because it adds `contracts/`: feature grilling
   (`af-grilling`), then `/speckit-specify` (as your agent invokes it) with the roadmap item's issue, which creates
   the `feat/` branch. Write the files below on that branch. Done when you are on the
   feature branch.
4. **Write `docs/data-model.md`** in the logical format: a table per stored concept with
   its kind and subject areas, `Exposed: yes` on every table whose rows the contract
   exposes (with its `<table>_uid`), the user table, a relationship row per foreign key
   with its type, a domain and a definition for every column, a validation rule for every
   closed list, subtype groups, computed values for what the product returns without
   storing. Done when every stored concept has a table, every value it only computes has a
   section, every column has a domain, a definition and an origin, every column holding
   personal, special or confidential data has its class, or its classes when several apply
   (`personal, confidential`; GR-DATA-015), and organisation values (model name, schema,
   export metadata) are in the `data-model:` block of `.factory/factory.yaml`, never in the
   model (GR-DATA-016).
5. **Generate the DDL, the package and the diagrams**: `python3 scripts/data_model_ddl.py`,
   `python3 scripts/data_model_package.py` and `python3 scripts/data_model_diagram.py`, then
   each with `--check`. Fix the model for every ERROR it names (a GR-DATA ID); a diagram
   ERROR of GR-DATA-019 that the model does not cause is fixed in the placement file
   `docs/data-model-layout.json` (the format reference, "Diagram placement"); explain every
   WARN in the pull request; never edit `docs/generated/schema.sql` or
   `docs/generated/data-model/`. Done when the three checks pass (a product that stores
   nothing has none of the files).
6. **Write `contracts/openapi.yaml`** by the contract rules; a draft the feature's plan
   puts in `specs/<feature>/contracts/` changes in the same pull request as the canon.
   Fixed-precision decimals are `type: string` with a `pattern` (core ADR-0051, GR-API-001),
   also when the prototype held a number; a resource is identified by its public identifier
   (`<table>_uid`), never by a `_key` column (GR-DATA-013); an optional field is `type: [<type>, "null"]`.
   Errors use core's `Problem` and `ProblemError` (a body that is not well-formed JSON is 422 unless
   the canon declares 400), every operation with a path or query parameter lists `422` for the
   parameter's validation (core T-57), nested objects are named components, and the
   `oauth2` scheme's scopes are the roles (the contract rules). In a product with a backend
   stack (`api` in `.factory/capabilities.json`) every operation written here carries
   `x-planned: <item>`, the roadmap item of P4 that builds it, so this pull request stays green
   before the backend exists (core T-29); `af-roadmap` names those items.
   The feature's `spec.md` names every file of `contracts/` it changes (CI `Contract`, canon
   check, core ADR-0050). Done when every resource of the data model the product exposes has
   its paths and schemas, and, with a backend stack, every operation its `x-planned` item.
7. **Complete and map the invariant vectors** (core FR-29):
   - every business rule `BR-NN` that maps an input to valid or invalid (a limit, a
     precision, a sum, a uniqueness within an object) has `tests/vectors/<invariant>.json`
     citing it in `rules`; write the missing ones in the format of `tests/vectors/README.md`
     (at least one valid and one invalid case, one condition per invalid case, decimals as
     strings, kebab-case error codes) and, with a UI, the registry entry in
     `web/src/domain/invariants.ts` that wraps the prototype's export (`af-prototype`'s
     `references/build.md`);
   - with a UI, a fixed-precision decimal the prototype still holds as a number moves
     to a string with the contract's pattern in its domain schema, with its edges (the
     form's conversion, sums in integer units), so that the vectors' string inputs and the
     contract agree (core ADR-0051);
   - a rule that is not of that kind (a lifecycle, an approval, a computed value without a
     verdict) gets no vector: name it with the reason in the report;
   - the schema or property of the contract that enforces each invariant names it:
     `x-invariants: [<invariant>]`, in that flow form on one line; a rule over stored state,
     which no schema of the request holds (the request may have no body), is named on the
     operation itself, and the operation lists the 409 that refuses it (the contract rules,
     "Invariants"); a 409 of that operation that no vector over the input can express (a
     precondition over stored state: the version is not a draft, a referenced row is inactive)
     is listed by its code in the operation's `x-preconditions` (the contract rules,
     "Preconditions", core #486);
   - the field validation errors of the operations that accept it carry the vector's
     `errorCode` as `code` (the contract rules, "Errors");
   - with a backend stack, write no backend code for the vectors at P3, with or without a UI:
     the API's registry entry comes with the P4 pull request that builds the first operation
     that reaches the invariant, and while only operations with `x-planned` reach it the API's
     vector runner reports the file as skipped (core #395). In a product without a UI no test
     runs the cases at P3; `check_vectors.py` still checks the files. A product made before
     core v0.3.3 has the older runner (a template file): take `api/tests/vectors.py` and
     `api/tests/test_invariants.py` from the template of that release.

   Done when every rule of that kind has a vector, every vector is named by an
   `x-invariants`, and, with a UI, `npm test` passes in `web/`.
8. **Validate**:
   ```bash
   python3 scripts/data_model_ddl.py --check
   python3 scripts/data_model_package.py --check
   python3 scripts/data_model_diagram.py --check
   uvx --from 'openapi-spec-validator==0.9.0' openapi-spec-validator contracts/openapi.yaml
   python3 scripts/ci/check_contract.py --base origin/develop
   python3 scripts/ci/check_vectors.py
   ```
   Done when all six pass.
9. **Compare with the prototype** (with a UI): for each Zod schema and its contract
   schema, compare field names, types, formats, required-ness, limits, enumerations and
   error codes. A decimal moved from a number to a string in step 7 is decided
   (core ADR-0051): list it, but do not ask about it.
   List every difference with your recommendation (usually the contract follows the
   accepted prototype, unless an FR or a source says otherwise) and ask the maintainer
   which is right. Fix the model and the contract, or record the prototype change as a
   follow-up. Done when no difference is undecided.
10. **Handoff checklist** before the report:
    - the three `--check` commands pass with no ERROR; every WARN is explained;
    - every table has a kind, a definition and a primary key; every master table has AK1;
      every exposed table has its `_uid` and the contract uses no `_key` name;
    - every closed list is a validation rule used by a column; no rule is unused;
    - the package holds 11 CSV files and `model.json`; no organisation value is in the model;
    - both diagrams `<Model>_logical.svg` and `<Model>_physical.svg` are opened in a browser
      (GR-DATA-020): every name readable inside its box, related tables next to each other,
      every line traceable from parent to child, the subtype symbol under its supertype;
      where not, pin cells in `docs/data-model-layout.json`
      (`python3 scripts/data_model_diagram.py --write-layout` writes the current placement as
      a start), regenerate and look again.
11. **Report**: the tables and the endpoints in a few lines, the vectors added and the rules
    without a vector (with the reason), the decisions taken, that data
    architects can review the model from the package and its two diagrams in
    `docs/generated/data-model/` (or, in erwin, Reverse Engineer from
    `docs/generated/schema.sql`), that the diagrams were checked by eye, and the next step: run
    `af-roadmap` to pass the P3 gate.

## Change (P3–P5)

The router sends a "model change" here after grilling settled it (`af-factory`'s
`references/paths.md`).

1. **Name the kind** of change with the maintainer (core ADR-0039) before any file
   changes:

   | Kind | Example | What changes |
   |---|---|---|
   | upstream representation | a supplier sends a decimal as a string | a new source version `SRC-NN@vN` (`af-intake`), the adapter and its tests; `docs/data-model.md` only in Origin, unless the meaning changes |
   | our model | a column to a domain of another precision, a free text to a validation rule | `docs/data-model.md`, the generated `schema.sql` and package, the contract, a migration from P4 |
   | API representation | a field's type in `contracts/openapi.yaml` | the contract and its version |

   When an FR or NFR states what changes (a precision, a limit), the wording changes
   first through `af-requirements` (a change request); otherwise the change is a task.
   Done when the kind and the requirement path are settled.
2. **Work on the full path**: the change lands on a `feat/` branch through
   `/speckit-specify`, because the contract changes. Done when you are on the branch.
3. **Change the models**: `docs/data-model.md` in its format, and `docs/domain-model.md`
   when a concept, relationship, rule or lifecycle changes. Regenerate with
   `python3 scripts/data_model_ddl.py`, `python3 scripts/data_model_package.py` and
   `python3 scripts/data_model_diagram.py`, pass the three `--check`, and check both diagrams
   by eye (Derive step 10, GR-DATA-020). A model still in the previous format with the legacy marker migrates
   first (the format reference, "The previous format"). Done when both models agree and the
   checks pass.
4. **Change the contract** and its version by the contract rules' version table: until the
   backend is accepted `0.x.y` (a breaking change, such as a narrower type, a new enumeration
   or a new refusal, bumps `x`; any other change `y`, an `x-invariants`-only change included);
   from `1.0.0` major, minor or patch (core ADR-0039), and the backend stack decides how two
   majors are served. Validate as in Derive step 8. Done when the validator and
   `check_contract.py` pass.
5. **Keep the vectors in step** (core FR-29): when the change alters a rule's limit,
   precision or enumeration, change the cases of its vector file (a new boundary, a new
   error code), the registry entry when the wrapped export changes (with a UI), and its
   `x-invariants`; a new rule of the input kind gets its vector as in Derive step 7. Done
   when `python3 scripts/ci/check_vectors.py` passes and, from P4, the backend's runner
   and, with a UI, `npm test` pass.
6. **Name what the plan needs** from P4, when a database already holds the data: the
   migration that applies the change, and for a narrowing change (a shorter length, a
   lower precision, a smaller range, a free text to a validation rule) the one-off check that counts the
   rows that would not fit, with the conversion for them; for data in production the
   expand/contract steps (add the new column, write both and backfill, switch reads, drop
   the old column in a later release; GR-DATA-017). A change of only a table's or column's
   comment (its logical name, definition, class or rule) changes `COMMENT ON` in `schema.sql`
   and needs a migration that sets it, because the database's comments are compared too
   (core ADR-0093; the backend stack's schema comparison prints the statements). The backend stack
   implements them. Done when the plan or the reply names each.
7. **Report**: the kind, the files changed, the vectors changed, the contract version, the migration and data
   check the plan needs, and the next step of the full path (`af-code-review`).
