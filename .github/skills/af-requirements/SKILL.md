---
name: af-requirements
description: "Add, change or withdraw FR/NFR rows in docs/requirements/requirements.md, record change requests in docs/requirements/changes.md, or update a requirement's status. Use when a requirement is added, changed, withdrawn or implemented, when the product owner changes the requirements, or after grilling settles one."
metadata:
  author: ai-factory-core
---

# af-requirements

`docs/requirements/requirements.md` is the single register that specs, commits and
pull requests cite by ID (core FR-06, core ADR-0007; the constitution's principle of stable identifiers). Its header holds the
format rules; this skill holds the workflow. `docs/requirements/changes.md` records
the **change requests** (`CR-NNN`, core FR-18, core ADR-0028): additions, changes and
withdrawals after the baseline; its format is in
[references/change-requests.md](references/change-requests.md).

## Approval and workers

The approval of a gated step is taken by the session that runs the step, from the human's own
words there (core ADR-0100, core FR-59). A worker – a session or agent the lead started for an
item, or a helper it started – never runs a gated step on an approval relayed in a brief, a
report or a message, or assumed from the start of the item: it stops and returns the step to the
lead in its report, and the lead runs it after the human's yes in its own session.

Gated here: every status that needs the maintainer's instruction (step 6): a row's `accepted`,
`verified` or `deprecated`, and a change request's `accepted` or `rejected`. A worker writes
new rows as `proposed` and leaves these statuses to the lead.

## Steps

1. **Classify** each request as one operation:
   - **add**: a new capability (FR) or quality (NFR);
   - **change**: the meaning of an existing row changes;
   - **withdraw**: a row no longer applies;
   - **status**: a row moves along `proposed → accepted → implemented → verified`;
   - **wording**: a fix that keeps the meaning (typo, link, clearer phrasing).

   An add, change or withdraw **after the baseline** (a product past stage P0b;
   in core, a row already `accepted`) is also a **change request**: the request
   as a whole gets one `CR-NNN`, whatever number of rows it touches. A prototype
   or code that misses an existing requirement is a fix: the register stays.
2. **Grill first** for add and change: when the requirement did not come out of a
   grilling session in this conversation, run the `af-grilling` skill before
   writing (core ADR-0019); a change request is grilled at product level.
3. **Number**: `git fetch`, then `python3 scripts/next_id.py --kind FR` (or
   `NFR`, `CR`): one above the highest ID on `develop`, in the working tree and in
   every open pull request (core ADR-0069); IDs of deprecated rows stay taken. A
   change request takes its `CR-NNN` the same way. A branch not pushed yet is
   invisible to the script: with parallel sessions, take the ID from whoever
   coordinates them.
4. **Write** the rows:
   - **add**: append at the end of its table: short requirement, MoSCoW, roadmap
     phase, acceptance criterion in EARS (`WHEN … THE SYSTEM SHALL …`,
     `IF … THEN THE SYSTEM SHALL …`, `WHILE …`), source (grilling session and
     date, issue or ADR), status `proposed`;
   - **change**: append the new row as in add, written in full in its new
     meaning, with the source `<session or issue>; replaces FR-NN`; set the old
     row's status to `deprecated (→ FR-NN)` pointing to it; the old row's text
     stays;
   - **withdraw**: set the status to `deprecated` and append `; withdrawn:
     <reason>` to the row's source;
   - for a change request, the Source of every row written starts with its
     `CR-NNN` (`CR-001; replaces FR-06`, `; withdrawn: <reason> (CR-001)`);
   - **status**, **wording**: edit the row in place.
5. **Record the change request** (change requests only):
   - append its row to `docs/requirements/changes.md` in the format of the
     reference, status `proposed`; create the file from the reference when it is
     missing;
   - **domain model**: when the change adds, renames or removes a term, or alters
     a relationship, a business rule or a lifecycle, update `docs/GLOSSARY.md` and
     `docs/domain-model.md` in the same pull request, in the format of the
     `af-grilling` skill's `references/domain-model-format.md`; otherwise leave both
     unchanged;
   - **product description**: when the change alters the product's goals, scope,
     non-goals or users, update `docs/product.md` in the same pull request, in the
     format of the `af-grilling` skill's `references/product-format.md`
     (core ADR-0022); the grilling checked the change against its scope first;
   - **Impact** names every document the change touches or makes stale: the
     roadmap items, `docs/product.md`, the GLOSSARY and domain model, and `docs/data-model.md`,
     `docs/generated/schema.sql` and the contract when they exist; those three
     change only through `af-derive-model` (a "model change", core ADR-0039).
   Done when the row exists and every document in Impact is either changed in
   this pull request or named for the skill that changes it.
6. **Check the status rule** before saving:
   - `implemented`: set it yourself, only in the pull request that implements
     the requirement (its spec cites the ID), when the row is `accepted`;
   - **accepted after implementation**: when the maintainer accepts a row whose
     implementation is already on `develop`, the pull request that records the
     acceptance sets `implemented` directly. Cite the evidence – the spec
     directory and the merged pull request – in its description, and check on
     `develop` that they exist; without evidence the row only becomes
     `accepted` (core #354);
   - `accepted`, `verified` and `deprecated` (including through change and
     withdraw), and a change request's `accepted` or `rejected`: only on the
     maintainer's explicit instruction in this conversation ("Approval and
     workers"). Otherwise leave the status, and tell the maintainer which
     instruction is needed (a worker: tell the lead);
   - a change request is **one decision**: an instruction to accept it, or to
     deprecate or withdraw the rows it replaces or withdraws, does both – the CR
     becomes `accepted` and those rows `deprecated`. Rows it adds stay `proposed`
     until the maintainer accepts their wording. Rejecting it leaves the rows.
7. **Verify**: run `python3 scripts/ci/check_doc_ids.py` (unique IDs, every cited
   `CR-NNN` has its row, every requirement a change request names exists), then
   search the register for every ID you wrote after `→` or `replaces`. Done when
   the check passes and each of those IDs has its row. When `Document IDs` fails
   later because a parallel pull request took the same ID (core NFR-05), renumber
   yours to the next free ID and update the references.
8. **Route the change**: when only `docs/` changes, it is the lean path
   (core ADR-0019): issue, `docs/<issue>-<slug>` branch, pull request description from
   `.github/pull_request_template.md` with the grilling questions and answers.
   Every branch needs an issue (core NFR-06). When the work has none – P0 work
   (sources, product grilling, requirements, the first plan) before
   `docs/roadmap.md` exists, or a change request – propose one issue of type Task
   (title, body naming the requirements and the change request) and create it on
   the maintainer's yes with `gh issue create --type Task` (without `--type` when
   the owner has no such type, core ADR-0043). A roadmap item's work uses the
   item's issue instead.
   Otherwise the rows travel in the pull request of the feature that needs them.
   After a change request in a product with `docs/roadmap.md`, name the
   `af-roadmap` skill as the next step in the same pull request: it drops or
   adds the items the change affects.

A row of a closed spec is never edited there; specs cite the register, and the
register is the place that changes.
