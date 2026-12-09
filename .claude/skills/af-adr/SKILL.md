---
name: af-adr
description: "Write an architecture decision record (MADR 4.0) in docs/adr/, supersede one, or record the maintainer's accept or reject. Use when a decision is made or wavered over, or when the maintainer accepts, rejects or replaces an ADR."
license: "MIT (adapted from mattpocock/skills; see LICENSE.txt)"
metadata:
  author: ai-factory-core
  upstream: "https://github.com/mattpocock/skills (domain-modeling: when to write an ADR)"
  upstream-commit: bbadaa631c37af594e5a05c9cefacd9956136b18
---

# af-adr

Decisions live in `docs/adr/` as MADR 4.0 records with an index in
`docs/adr/README.md` (core FR-06, core ADR-0007; the constitution's principle on decisions).

## Is it an ADR?

Propose an ADR only when all three hold; otherwise the decision belongs in the
spec's Clarifications, a requirement row or the pull request description:
1. **hard to reverse**: changing your mind later is costly;
2. **surprising without context**: a future reader will ask "why this way?";
3. **a real trade-off**: there were genuine alternatives and one was chosen for
   reasons.

## New ADR

1. **Settle it**. When the maintainer is still choosing between options, run the
   `af-grilling` skill first. When the test above fails, say so and name the
   better home; write the ADR only if the maintainer still asks for one. Done
   when the maintainer has stated the chosen option and its reasons.
2. **Check for conflicts**: search `docs/adr/` and the register for decisions
   and requirements the new one contradicts. Name each to the maintainer; an
   ADR it replaces goes into `supersedes`, a requirement it changes goes through
   the `af-requirements` skill.
3. **Number**: `git fetch`, then `python3 scripts/next_id.py --kind ADR`: one above
   the highest number on `develop`, in the working tree and in every open pull
   request (core ADR-0069). A branch not pushed yet is invisible to it: with
   parallel sessions, take the number from whoever coordinates them. Numbers are
   never reused.
4. **Write** `docs/adr/ADR-NNNN-<kebab-title>.md` from
   [assets/adr-template.md](assets/adr-template.md): status `proposed`, `date`
   today, `decision-date` empty, `deciders` the maintainer. Cite FR, NFR and ADR
   IDs instead of restating them; every option gets its good and bad points.
   Confirmation names a check, or the review step that verifies the decision
   when no check exists.
5. **Index**: append a row at the end of the index table in
   `docs/adr/README.md`: link, title, `proposed`, and `–` under "Refined by"
   when the index has that column.
6. **Supersede** (when the new ADR replaces one): set `supersedes: ADR-NNNN` in
   the new one. The old ADR changes only when the new one is accepted (below).
7. **Refines** (when the new ADR narrows or extends an older one that stays in
   force): set `refines: ADR-NNNN[, ADR-NNNN]` in the new one and add the new
   ADR to the "Refined by" cell of each named ADR's index row (ascending,
   comma-separated; `–` when none). When the index has no "Refined by" column,
   add it to the header and every row first. Say "Refines ADR-NNNN" in More
   Information as well. Supersede and refine exclude each other for one target.
8. **Verify**: run `python3 scripts/ci/check_doc_ids.py`. Done when it passes:
   every ADR named in `supersedes` and `refines` exists and the "Refined by"
   cells match the `refines` fields (core #354).

## Status change

Only on the maintainer's explicit instruction in this conversation ("accept
core ADR-0021", "reject core ADR-0021"). Then:
- set `status` (`accepted` or `rejected`) and `decision-date` today, and the
  index row's status;
- on acceptance of a superseding ADR, also set the old ADR's `status:
  superseded` and `superseded-by: ADR-NNNN`, and its index row (the check fails
  an accepted ADR whose `supersedes` targets are not marked);
- old ADRs are never rewritten otherwise; a changed decision is a new ADR.

A decision-only change touches only `docs/` and takes the lean path (core ADR-0019):
the pull request description records the decision and the grilling answers.
