---
name: af-code-review
description: "Review the change on a work branch by axes (spec, standards, contract, data, ui), one fresh reviewer per axis, and record the round in specs/<feature>/review.md. Use before a pull request, when asked to review a branch or a change, or when af-pr finds no review of the current HEAD."
---

# af-code-review

The review is the quality gate CI cannot provide (core FR-48, core ADR-0030; layer L4 of
core ADR-0010): does the change do what its spec says, and does it follow the
standards? It judges; it does not repeat CI checks (IDs, commit messages, spec
artefacts, generated files, tests passing).

## Severity

| Severity | Meaning |
|---|---|
| P0 | Violates a MUST rule, the constitution, an accepted ADR or an acceptance criterion; or breaks the contract. |
| P1 | Deviates from the spec; a missing test; a missing `docs/` update for changed behaviour. |
| P2 | Violates a SHOULD rule; maintainability. |
| P3 | Nit. |

Open P0 and P1 findings block the pull request (`af-pr`, CI `Review record`).

**User-visible defect** (core ADR-0056): delivered behaviour of this story or an
earlier one that breaks an FR, an NFR, an acceptance criterion or a UX MUST rule
in a way its user can observe (in a product, the person using the screen or the
API; in core, the product team using a script, a skill or a check). It is at
least P1, whatever reference found it (a pattern, a heuristic or a guideline
included), and P0 when it breaks a MUST rule or an acceptance criterion. A gap
that a later roadmap item plans (a user story or a task of `docs/roadmap.md`) is
not a defect: cite that item, and the finding keeps its severity.

## Finding format

One table row per finding, the same for every reviewer and for the record:

```markdown
| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R1-1 | P1 | spec | docs/tech.md:12 | II | Behaviour of X changed; docs/tech.md still describes Y. | open |
```

- **Location**: `path:line` (or `path` for a whole file, `–` for a missing file
  named in the finding).
- **Cites**: the rule, requirement, ADR or principle the finding rests on
  (`GR-GIT-001`, `FR-03`, `ADR-0019`, `II` for a constitution principle, `AC US1/2`
  for acceptance scenario 2 of User Story 1). A finding with nothing to cite is
  at most P2. A finding that matches a guardrail rule cites its `GR-…` ID, and the
  rule's level sets the severity: MUST P0, SHOULD P2 (core ADR-0058).
- **Status**: `open`, `fixed in <sha>`, `overridden: <reason>`, `carried: R<n>-<m>`
  (the next round still finds it, as that row), `deferred: #<issue>` (P2 and P3
  only, set by `af-pr`) or `bug: #<issue>: <the maintainer's words>` (P1 only, see
  "Overrides and bugs"). A finding is `open` only in the last round, or as a
  P2 or P3 of a narrow round (see "Rounds"), for `af-pr`, which defers it; no
  finding stays `open` when the pull request merges (core ADR-0076).

## Rounds (core ADR-0041, core ADR-0056, core ADR-0071)

- **Round 1** reviews the whole range. **Round n > 1** reviews only the delta
  `<previous round's SHA>..HEAD`; each reviewer also gets the previous round's
  findings of its axis (all severities), says for each whether it is fixed or
  still open, and reports new findings only in lines the delta changes (a P0
  anywhere).
- **Stop.** A round with the verdict `pass` or `pass with remarks` ends the
  review. Do not run a round only to confirm fixes of P2 or P3 findings; a
  commit after the last round that changes more than the record still needs a
  delta round.
- **Counting** (core ADR-0071). On the full path a round is either a review
  round or a technical round (below). "Round 3", "round 4" and "after the
  third" in this skill count **review rounds** only; the heading number counts
  all rounds. On the lean path there are no technical rounds: the `Review:`
  line's number counts every round.
- **After review round 3**, whatever its verdict, the author commits only fixes
  of open P0 and P1 findings; the remaining P2 and P3 are deferred (`af-pr`), so
  a passing review round 3 ends the review.
- **Escalation.** A review round 4 runs only when review round 3 is `blocked`,
  or when a commit after a passing review round 3 changes more than the record
  and is no technical delta. Then stop and ask the maintainer to override each
  open P0 and P1 with a reason, to move an open P1 to a Bug, or to allow more
  rounds. Their yes covers review rounds 4 and 5: review round 4 starts with
  `Escalated: <the maintainer's words, verbatim>`, review round 5 needs no new
  one. Every review round after the fifth needs its own `Escalated:`. Only the
  session that runs the review takes the yes ("Approval and workers").
- **Narrow rounds.** Every review round after the third, and every technical
  round, records `Scope: narrow` and reviews the delta as above. Only a P0 or
  P1 in lines the delta changes blocks, plus a new P0 anywhere. A new P2 or P3
  is not fixed in this pull request: it stays `open` in the round for `af-pr` to
  defer. A passing narrow round ends the review without a
  confirming round.
- **Technical rounds** (full path only). A round is technical when the previous
  round is not `blocked` and its whole delta is either a fix of a failing CI
  check (`ci`) or a merge of the base whose tree is not git's own merge of its
  parents – resolved conflicts or an edit in the merge commit (`base merge`; the
  delta has no other commit of the branch). It records `Kind: technical –
  <ci|base merge>: <one sentence on what failed or conflicted>` and
  `Scope: narrow`, reviews as a narrow round, and is not a review round. Two
  technical rounds need no escalation; before a third, and every later one, stop
  and ask the maintainer, and record their words in its own `Escalated:`. A
  delta that also fixes findings or changes behaviour is a review round. A clean
  merge of the base needs no round at all. On the lean path the same deltas get
  an ordinary round, counted by the `Review:` line's number.

## Approval and workers

The approval of a gated step is taken by the session that runs the step, from the human's own
words there (core ADR-0100, core FR-59). A worker – a session or agent the lead started for an
item, or a helper it started – never runs a gated step on an approval relayed in a brief, a
report or a message, or assumed from the start of the item: it stops and returns the step to the
lead in its report, and the lead runs it after the human's yes in its own session.

Gated here: a review round escalation (review round 4, and every review round after the
fifth), a third or later technical round, an override of a finding and a P1 moved to a Bug. A
worker that reaches one stops, writes no `Escalated:` line and no `overridden:` or `bug:`
status, and returns the open findings to the lead.

## Steps

1. **Range.** The base is the pull request's base when one exists, else `branch.base`
   of `python3 scripts/factory_status.py --json` (the review of a hotfix runs on its
   `hotfix/` branch against `main`). Run `git fetch origin <base>`. Find the
   previous round: full path, the last round of `specs/<feature>/review.md`; lean
   path, the line `Review: round <n> at <sha>, verdict <verdict>` of the pull
   request description (or its draft). Without one this is round 1 on the range
   `$(git merge-base origin/<base> HEAD)..HEAD`. With one:
   - its verdict is `pass` or `pass with remarks` and no commit after its SHA
     changes more than the record: report "the review is complete" and stop;
   - full path only: its verdict is not `blocked` and the delta is only a CI
     fix or a resolved merge of the base: this is a technical round n + 1 (see
     "Rounds"); before the third technical round, and every later one, stop and
     ask unless the maintainer allowed it in this conversation ("Approval and
     workers");
   - the next round would be review round 4, or review round 6 or later
     (counted as in "Rounds"; on the lean path n + 1 itself), and the maintainer
     has not allowed another round in this conversation ("Approval and workers"):
     stop and ask (after an escalated review round 4, review round 5 needs no new
     question);
   - otherwise this is round n + 1 on the delta `<its SHA>..HEAD`, narrow when it
     is the fourth or a later review round.
   With no commits in the range, report "nothing to review" and stop.
2. **Path and inputs.** Full path: the range adds a spec directory
   `specs/<feature>/`; the inputs are the range and that directory's `spec.md`,
   `plan.md` and `tasks.md`. Lean path (only `docs/` changed, core ADR-0019; in core also the root
   `CHANGELOG.md`, core NFR-10): the
   range and the pull request description (or its draft). Nothing else goes to
   a reviewer: not your own reasoning, not the author's explanations, not the
   conversation (core spec 057 FR-003). A reviewer reads the repository's rules and registers
   that its checklist names.
3. **Axes.** Always `spec` and `standards`. Read `.factory/file-classes.json`
   (written by `factory sync`); list the changed paths with
   `git diff --name-only <range>` (round 1), or for a delta round only the
   branch's own commits, `git log --no-merges --name-only --format= <previous SHA>..HEAD --not origin/<base>`. Add `contract` when a changed path matches a
   glob of class `contract`, `data` when one matches a glob of class `data`, and
   `ui` when one matches a glob of class `ui` (core FR-24, core ADR-0037). A change without a
   `ui` path gets no `ui` axis and no line about a UI review.
4. **Screenshots** (axis `ui` only, core spec 061 FR-003). The `ui` reviewer judges
   the screens, so capture them first, into a scratch directory outside the
   repository (`<shots>`):
   - Product: in `web/`, `npm ci` when `node_modules` is missing, then
     `npm run e2e:shots -- <shots>` (the end-to-end tests run and save one image
     per checked state, in light and dark mode).
   - Core: make a scratch product from the working tree,
     `uv run generator/factory_init.py --product review --stack react --skip-speckit <scratch>`,
     then in `<scratch>/web` run `npm ci`, `npx playwright install chromium` and
     `npm run e2e:shots -- <shots>`.
   - Changed baselines: for each changed `…/e2e/__screenshots__/**.png` in the
     range, write the merge base's version (`git show <merge-base>:<path>`, when it
     exists) and HEAD's next to each other as `<pairs>/<path>.before.png` and
     `.after.png`, in a second scratch directory `<pairs>` (`e2e:shots` accepts
     only a new directory or one of its own earlier runs).
   When the application does not build or a test fails, stop: report that the
   `ui` axis cannot run and why, and run no review round until it is fixed. Never
   review the `ui` axis without the screenshots.
5. **Run.** Start the `af-reviewer` agent once per axis, in parallel where your
   tool can, each with exactly: the axis, the range, the input files of step 2
   and the axis checklist `references/axis-<axis>.md` of this skill, named by its
   path in your tool's copy of this skill so the reviewer can read it
   (core ADR-0091). For `ui` add:
   the UX standard and the aesthetic rules (product: `.factory/design/UX.md` and
   `DESIGN.md`; core: `design/`), the catalogue index
   (`web/src/components/ui/README.md` of the product or of the scratch product),
   the screenshot directory `<shots>` and the before and after pairs in `<pairs>`. When your
   tool cannot run agents in parallel, start them one after another; when it cannot
   start agents at all, review the axes yourself, one after another, each time
   reading only the same inputs and that axis's checklist (for `ui`, look at the
   images). The result is the same either way; only the `Reviewers:` line differs:
   `subagent` when reviewers ran as agents (in parallel or not), `sequential` when
   you reviewed the axes yourself. A reviewer runs read-only git commands; in a tool
   that asks before running a command, a command nobody approves stops the reviewer,
   so approve them or run the axes yourself. A tool that
   cannot read images reviews `ui` from the code only and says so in the record's
   findings (P2, `Cites` core ADR-0037). In round n > 1 give each reviewer also the
   previous round's findings of its axis (ID, severity, location, finding), and
   in a narrow round (after the third review round, and every technical round)
   the line `Scope: narrow` (new P2 and P3 findings are reported but not fixed in
   this pull request). In a `base merge` round give each reviewer the resolution
   itself, `git show --remerge-diff <merge>` for each merge commit of the delta:
   it shows what the merge changed beyond git's own merge. Done when every axis has
   returned the status of each previous finding and a table of new findings or
   `No findings.`
6. **Merge.** This round's findings are the previous findings still open and
   the new ones; a P2 or P3 of a narrow round is not carried into the
   next round: it stays in its own round for `af-pr`. Drop duplicates (same
   location and cause: keep the higher severity), number the findings
   `R<round>-<n>` in severity order, and set the verdict: `blocked` (any P0 or
   P1), `pass with remarks` (only P2 or P3), `pass` (no findings). CI checks
   that the verdict matches the findings. In a narrow round, a new P1 outside
   the delta's lines is not reported (a new P0 is, anywhere), and every new P2
   or P3 stays `open` for `af-pr`, which defers it.
7. **Record.**
   - Full path: append a round to `specs/<feature>/review.md` in the format of
     [references/review-record.md](references/review-record.md), with the
     reviewed HEAD SHA (`git rev-parse --short HEAD` before the record commit),
     the `Reviewers:` line (`subagent` or `sequential` as in step 5, and the model
     your tool reports), on a technical round the `Kind:` line, on every narrow round the
     line `Scope: narrow`, and on review round 4, every review round after the
     fifth and every technical round after the second the `Escalated:` line. For each finding `open`
     in the previous round, except a P2 or P3 of a narrow round
     (it stays `open` there for `af-pr`, as in step 6), set its status there:
     `fixed in <sha>` when the reviewer reports it fixed (the last commit of the
     delta that changes its file, `git log -1 --no-merges --format=%h <previous SHA>..HEAD --not origin/<base> -- <file>`, else the
     last commit of the delta that changes more than the record), or
     `carried: R<n>-<m>` naming its row in this round. Commit the record alone:
     `chore: #<issue> record review round <n>` (core NFR-13, the issue from the branch
     name). A commit that changes only the record – `review.md`, and the execution record `usage.json`
     that `af-pr` writes beside it (core ADR-0096) – does not need a new round.
   - Lean path: return the summary (verdict, axes, findings, the `Reviewers:`
     line, and from round 4 `Scope: narrow` and the `Escalated:` line, counted by
     the `Review:` line's number: the lean path has no technical rounds)
     for the pull request description and the line
     `Review: round <n> at <sha>, verdict <verdict>`, which CI `Review record`
     reads; `af-pr` puts both under "How it was checked".
8. **Report** to the maintainer: verdict, axes run, the findings table, and
   what comes next: when `blocked`, fix the open P0 and P1 findings as new
   commits, then a delta round (or override them, or move a P1 to a Bug, see
   below); when it passes, the review is complete and `af-pr` defers or fixes
   the P2 and P3 findings (after a narrow round – after review round 3 or a
   technical round – it only defers them). Name the escalation that covers the
   next round when one is due: after review round 3, review round 5 runs under
   review round 4's `Escalated:` and review round 6 or later needs a new one;
   after a second technical round, at any point, a third technical round needs
   its own.

## Overrides and bugs

A finding the maintainer rejects becomes `overridden: <reason>` in the round
where it is open. Copy the maintainer's reason verbatim, in the language they
wrote it in: do not translate, shorten or rephrase it (the language exception of
core ADR-0037; the `standards` axis does not flag it). Only the
maintainer overrides, in the session that runs this skill ("Approval and
workers"); never mark a finding overridden or fixed on your own
judgement, and never edit a finding's severity to unblock a pull request.
In a narrow round a P2 or P3 is not overridden: it is deferred (core ADR-0056;
no P3 stays open, core ADR-0076).

A P1 the maintainer does not want fixed in this pull request may move to a Bug
(core ADR-0056). A P1 cannot be deferred, so when the maintainer says not to fix
one, ask them to choose: fix it, override it with a reason, or move it to a Bug.
Never assume the answer. On a yes to the Bug:

1. Run `af-triage` with the finding as the report: it proposes the issue and
   creates it with `gh issue create --type Bug` on the maintainer's yes
   (core ADR-0034, core ADR-0040).
2. Set the finding's status to `bug: #<issue>: <the maintainer's or product
   owner's words, verbatim>`, in the round where it is open (the language
   exception covers the words).
3. Commit `review.md` alone: `chore: #<issue> record bug of <IDs>`.

A P0 cannot move to a Bug: it is fixed or overridden. P2 and P3 findings keep
`deferred: #<issue>`.

## Gotchas

- A new commit after a round (other than the record itself – `review.md` and
  `usage.json` of the spec directory – or a clean merge of the base) needs a new round; CI `Review record` fails otherwise. A merge of the
  base with resolved conflicts needs a round: a technical `base merge` round on
  the full path, an ordinary one on the lean path.
- A finding about something CI already checks is noise; leave it out.
- Round 1 reads the diff of the whole range, not only the last commit; a later
  round reads only its delta.
