# Review record format

`specs/<feature>/review.md` holds every review round of one feature, oldest
first. CI `Review record` (`scripts/ci/check_review_record.py`) parses it, so
keep the shape exact.

```markdown
# Review record: <feature directory name>

## Round 1 – 2026-11-30 – `abc1234`

Axes: spec, standards, contract, ui

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R1-1 | P1 | spec | docs/tech.md:12 | II | The merge train change is not in docs/tech.md. | fixed in `def5678` |
| R1-2 | P2 | standards | scripts/x.py:3 | GR-LOG-004 | Event name is free text. | carried: R2-1 |
| R1-3 | P1 | ui | web/src/features/orders/OrdersPage.tsx:20 | UX-ACT-01 | The order screen has two primary actions. | overridden: świadomie, druga akcja zniknie w F2 |

Verdict: blocked

## Round 2 – 2026-11-30 – `def5678`

Axes: spec, standards

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R2-1 | P2 | standards | scripts/x.py:3 | GR-LOG-004 | Event name is free text. | deferred: #88 |
| R2-2 | P3 | spec | docs/tech.md:14 | – | "train" and "merge train" are mixed. | deferred: #88 |

Verdict: pass with remarks
```

A round after the third (core ADR-0056) carries `Scope: narrow` before `Axes:`, and round 4
and every round after the fifth `Escalated:` before it:

```markdown
## Round 4 – 2026-12-01 – `0a1b2c3`

Escalated: zgoda na rundy 4–5, tylko poprawki

Scope: narrow

Axes: spec, standards

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R4-1 | P1 | ui | web/src/features/lines/LineDialog.tsx:40 | AC US2/1 | The dialog's content runs past the card and clips "Add raw material". | bug: #57: naprawimy w T-03 |
| R4-2 | P2 | standards | web/src/api/lines.ts:12 | – | The mapping repeats the one in formulas.ts. | deferred: #58 |

Verdict: blocked
```

A technical round (core ADR-0071) – a CI fix or a resolved merge of the base after a round that
did not block – carries `Kind:` before `Scope: narrow`:

```markdown
## Round 4 – 2026-12-02 – `4d5e6f7`

Kind: technical – ci: ShellCheck SC2016 in the new test

Scope: narrow

Axes: spec, standards

Reviewers: subagent, claude-opus-5-5

No findings.

Verdict: pass
```

Rules (CI `Review record`, `scripts/ci/check_review_record.py`, core ADR-0030, core ADR-0041, core ADR-0056 and core ADR-0071):

- Heading ``## Round <n> – <YYYY-MM-DD> – `<sha>` ``: `n` counts 1, 2, 3 … in order;
  the SHA (7 to 40 hex characters) is the HEAD the round reviewed, before the record
  commit, and no two rounds share one.
- Review rounds and technical rounds are counted apart (core ADR-0071): "round 4" and "after
  the third" below count review rounds, the rounds without `Kind:`; the heading number counts all.
- `Escalated: <the maintainer's words, verbatim>`: first line of review round 4 and of every
  review round after the fifth; the escalation of round 4 also covers round 5 (core ADR-0056).
  Also the first line of the third and of every later technical round (core ADR-0071).
- `Kind: technical – <ci|base merge>: <one sentence>`: only on a technical round (full path only;
  the lean path has none and its `Review:` line counts every round), after
  `Escalated:`. It follows a round that is not `blocked`, so it is never round 1; a `base merge`
  round's delta has no commit of the branch other than the record (core ADR-0071).
- `Scope: narrow`: in every review round after the third (core ADR-0056) and every technical round.
- `Axes:` lists the axes that ran. There is no line about a UI review: axis `ui` is in
  `Axes:` when it ran (core ADR-0037). Together the rounds hold `spec`, `standards` and every
  axis the changed files require by their class; the last round holds those its own
  delta requires.
- `Reviewers: <subagent|sequential>, <model>`: how the axes ran and the model the tool
  reports, whatever the tool (a declaration; `claude-opus-5-5` in the examples above is
  only an example).
- Findings: the table of the skill's finding format, or the line `No findings.`
- Status: `open`, `fixed in <sha>` (backticks optional), `overridden: <reason>` with a
  non-empty reason given by the maintainer, copied verbatim in the language they used
  (core ADR-0037), `carried: R<n>-<m>`, `deferred: #<issue>` or `bug: #<issue>: <words>`
  (P1 only: the Bug issue and the maintainer's words, verbatim, core ADR-0056).
  - An earlier round has no `open` P0 or P1. Its `carried:` names a row of the next round
    with the same or a higher severity. Its `fixed in <sha>` names a commit on the
    branch, after that round's SHA, that changes more than this file.
  - The last round has no `fixed in` or `carried:` and no `open` finding: a P3 is
    fixed, overridden or deferred like a P2 (core ADR-0076). `deferred:` is for P2 and P3 only.
  - A narrow round (after the third, or technical) holds no P2 or P3 other than
    `deferred: #<issue>` (core ADR-0056, core ADR-0076): its remarks are neither fixed,
    carried nor overridden, and `af-pr` defers them in their own round.
- `Cites`: every `GR-<DOM>-NNN` names a rule at the head – in `policies/` in core, in
  `.factory/policies.md` in a product, which lists only the rules that apply to it
  (core ADR-0058). This holds for every round and for a findings table in a lean description.
- `Verdict:` `pass` (no findings), `pass with remarks` (only P2 or P3) or `blocked` (any
  P0 or P1), as set when the round ran; it is not rewritten when statuses change
  later. The last round may be `blocked` only when each of its P0 findings is overridden
  and each P1 overridden or moved to a Bug (`bug:`).
- After the last round's SHA the branch has only merge commits, commits of the base
  (brought in by a merge) and commits that change nothing but this file. Each such merge has
  two parents and the tree git's own merge of them gives (`git merge-tree --write-tree`): a
  merge with resolved conflicts or an edit needs a `base merge` round (core ADR-0071). The lean
  path's `Review:` line follows the same rule.
