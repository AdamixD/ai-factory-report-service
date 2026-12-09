# Invariant vectors

An **invariant** is a business rule that always holds, whoever checks it: "a share is greater
than 0, at most 100 and has at most three decimals". A **vector file** holds that rule's cases
as data, so every implementation of the rule (the prototype now, the backend later) runs the
same cases and must give the same answers (ai-factory-core ADR-0016, FR-29). The pattern is
the [JSON-Schema-Test-Suite](https://github.com/json-schema-org/JSON-Schema-Test-Suite).

## Format

One file per invariant, `tests/vectors/<invariant>.json`, validated against
`.factory/schemas/invariant-vectors.schema.json` (managed by ai-factory-core; never edit it):

```json
{
  "invariant": "share",
  "description": "A share is greater than 0, at most 100 and has at most three decimals.",
  "rules": ["BR-03"],
  "cases": [
    { "name": "three decimals", "input": "12.345", "valid": true },
    { "name": "exactly 100", "input": "100", "valid": true },
    { "name": "four decimals", "input": "12.3456", "valid": false, "errorCode": "share-too-many-decimals" },
    { "name": "zero", "input": "0", "valid": false, "errorCode": "share-not-positive" }
  ]
}
```

- `invariant`: kebab-case, equal to the file name.
- `rules`: the `BR-NN` of `docs/domain-model.md` or the `FR-NN` the invariant implements.
- `cases`: at least one valid and one invalid case; names unique in the file; `input` is any
  JSON value (a field, an object, a list).
- `errorCode`: required for an invalid case, forbidden for a valid one; a stable kebab-case
  code, never a message. Messages belong to the user interface and may change; codes do not.
- An invalid case breaks **exactly one** condition, so the expected code never depends on the
  order in which an implementation checks.
- Fixed-precision decimals are **strings** (`"12.345"`, ai-factory-core ADR-0051), in the
  input and in the domain schema.

## Who writes, completes and passes them

| Stage | What happens |
|---|---|
| P1 prototype | each business rule implemented in the domain gets its vector file and a registry entry; the rule's cases live only in the vector, never in a unit test |
| P3 data model and contract | every business rule that maps an input to valid or invalid has a vector; the schema or property of `contracts/openapi.yaml` that enforces it names it in `x-invariants: [<invariant>]`, and a Problem Details `errors[]` entry carries the vector's `errorCode` as `code` |
| P4 backend | the backend's runner passes the same files |

Each stack's runner validates the files and runs every case in the stack's unit tests.

## Check

```bash
python3 scripts/ci/check_vectors.py
```

It checks the format (with the schema, through `uvx`), the file names, unique case names,
that every rule cited exists and, once `contracts/openapi.yaml` exists, that its
`x-invariants` and these files match. CI runs it in the `Contract` job.
