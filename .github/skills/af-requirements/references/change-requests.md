# Change requests (`docs/requirements/changes.md`)

A **change request** is an addition, change or withdrawal of FR or NFR rows after
the **baseline**: in a product, once it has passed stage P0b (`docs/roadmap.md`
exists); in core, once the row is `accepted`. It may come from the prototype
acceptance, a new source version or the product owner directly. It is a record of
the requirements, not a pull request type: it travels in a `docs` pull request
and later gives rise to `feat` work. Before the baseline, rows change through the
plain operations; a prototype or code that misses an existing requirement is a
fix.

```markdown
# Change requests

Changes to the requirements after the baseline: the product passed stage P0b
(`docs/roadmap.md` exists). The `af-requirements` skill maintains it; the format
is in its `references/change-requests.md`.

Rules:
- IDs `CR-NNN` are never reused; new rows are appended with the next free ID on `develop`.
- Type: `add`, `change` or `withdraw`. Status: `proposed → accepted | rejected`.
- The register's Source column, `docs/roadmap.md` and acceptance records cite a change
  request by its ID; CI (`Document IDs`) rejects duplicate and unknown CR IDs.

| ID | Change | Type | Requirements | Origin | Impact | Issue | Status |
|---|---|---|---|---|---|---|---|
| CR-001 | Variants A/B of a formula instead of linear versions | change | FR-06 → FR-09 | prototype-v1 (2026-12-10), product owner | roadmap E3, US-07; GLOSSARY variant; domain-model lifecycle | #57 | proposed |
| CR-002 | No allergen report: the supplier provides it | withdraw | FR-08 | product owner 2026-12-12 | roadmap E5 | – | accepted |
```

| Column | Rule |
|---|---|
| ID | `CR-NNN`, at least three digits, the next free one on `develop`; never reused, also after `rejected` |
| Change | one sentence in English: what the product must do differently |
| Type | `add` (new rows), `change` (new rows replace old ones), `withdraw` (rows deprecated without a successor); a request that mixes them takes the dominant type and lists every row |
| Requirements | the rows affected, comma-separated: `FR-06 → FR-09` for a replacement, the ID alone for an addition or withdrawal; every ID exists in the register (CI) |
| Origin | where it came from: an acceptance record (`prototype-vN` and date), a source (`SRC-NN@vN §<section>`), or a person's role and date |
| Impact | the documents it changes or makes stale: roadmap items, GLOSSARY, domain model, data model, contract; `–` when none |
| Issue | the GitHub issue of the pull request that records it, `#<number>`, or `–` |
| Status | `proposed` when recorded; `accepted` or `rejected` only on the maintainer's explicit instruction. Accepting the change and deprecating the rows it replaces or withdraws are one decision: either instruction sets both. Rows it adds are accepted separately (their wording) |

Rules:
- One row per request; a request that touches several rows lists them all.
- A `rejected` request keeps its row; the rows it proposed are not written or are
  withdrawn.
- Progress of the implementation lives in the FR statuses and the roadmap, never
  in this table.
- Rows are appended at the end; earlier rows change only in their Status and
  Issue.
