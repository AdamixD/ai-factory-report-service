---
name: af-roadmap
description: "Write or refresh the development plan docs/roadmap.md of a product or of core (stage, gate, the current epic and its user stories and tasks, their states) and open typed issues for the epic and its ready items. Use after product grilling, after a story merges, at a stage gate, after a change request, or when asked what to build next."
metadata:
  author: ai-factory-core
---

# af-roadmap

`docs/roadmap.md` is the product's plan and the record of its **stage** (core FR-31,
core ADR-0025); core keeps one too, with its own stages (see "In core" below,
core ADR-0044). The router reads the stage from it; agents read the order of work from
it; GitHub issues exist only for the current epic and its nearest `ready` items,
typed and linked as sub-issues (core ADR-0040, core ADR-0043). This skill is its
only writer. The format is in
[references/roadmap-format.md](references/roadmap-format.md); CI `Roadmap`
(`scripts/ci/check_roadmap.py`) checks it.

Plan as a **rolling wave**: the current epic in detail (Now: its row, then its user
stories `US-<nn>` and tasks `T-<nn>`), the next stages as epics with entry
conditions and open questions (Next), the rest as epics per area (Later); finished
epics with their items in Done. Detail arrives just in time: a user story's specification comes from
feature grilling when it starts, not from the roadmap.

## In core

`.factory/factory.yaml` with `kind: core` changes these points; everything else
applies as written.
- **Stages** are core's milestones `KM2, KM3, KM3b, KM4, KM5` (the table in the
  reference). A stage moves when its evidence exists: the annotated release tag on
  `main` (`git tag -l 'v*'`, `git cat-file -t <tag>` prints `tag`; core ADR-0021), or
  for KM4 → KM5 the maintainer's record that the pilot ended. There are no sources,
  prototype or data model, so step 1 reads no `docs/sources/` and step 2 checks only
  the tag and the open deferred review findings.
- **One epic per stage**: Now holds the current stage's epic and its items; the next
  stage's epic and its items stand in Next, later stages' epics in Later. An area epic
  the maintainer schedules before the next stage's epic (in core, E7 for `v0.4.0`)
  stands first in Next with its known items; at the stage move it becomes Now's epic
  instead, and the stage's evidence is unchanged.
- **Notes** may carry a trace `vault: F<n>.<m>` to the maintainer's design vault;
  core never reads the vault, and the trace is never a state nor an item's
  context (step 3).
- Deferred review findings block a core stage move as a product's (gate
  `deferred-findings`, step 2; core ADR-0054, core ADR-0059).

## Steps

1. **Ground.** Read `.factory/factory.yaml` (`kind: core`, or in a product `ui`,
   decides the stage list), the
   register `docs/requirements/requirements.md` (every FR row and its status),
   `docs/sources/README.md`, `docs/requirements/changes.md`, `docs/GLOSSARY.md`
   and `docs/domain-model.md` if they exist, the existing `docs/roadmap.md`, and
   the open issues (`gh issue list`).
   Done when you can name the current stage and every FR that is not
   `deprecated`.
2. **Check the gate.** The plan is first written at the first gate after product
   grilling (P0b → P1 with a UI, P0b → P3 without; the stacks' `provides:` in
   `.factory/capabilities.json`, core ADR-0047): the register
   holds accepted Must requirements. With no accepted FR rows, stop and name the
   step that is missing (`af-grilling` at product level, then `af-requirements`).
   When moving the stage, confirm the gate's "Done when" holds (for P2 → P3 an
   acceptance record from `af-prototype`; for P3 → P4 the logical model
   `docs/data-model.md` with `python3 scripts/data_model_ddl.py --check` passing and a
   valid `contracts/openapi.yaml`, both from `af-derive-model`; with a backend stack
   (`api`), every operation of the canon is built or carries `x-planned: <item>` naming a
   P4 item of this plan; for P4 → P5 with a backend stack, no `x-planned` marker is left in
   the canon, core T-29). Every stage move also
   needs no open deferred review findings (gate `deferred-findings` of
   `python3 scripts/factory_status.py --json`; without GitHub, list them with
   `gh issue list --search "Deferred review findings of in:title" --state open` or stop;
   core ADR-0054, in core too: core ADR-0059). While one is open, do not move the stage: name each issue and
   resolve every finding in it, on the maintainer's yes, as one of:
   - fixed: name the commit;
   - closed with a reason (obsolete and knowingly dropped included);
   - moved to a named roadmap item or issue of the next stage – never to another
     deferred-findings issue; a finding that violates an FR or NFR goes through
     `af-triage` to its own Bug.
   Tell the maintainer all three, including that a move to another deferred-findings
   issue does not count: a finding already marked "moved to" one is still unresolved.
   Duplicates across issues may be consolidated into one. Write the resolution next to
   each finding in its issue and close the issue when every finding has one.
   Done when the stage you will write is justified by evidence in the repository.
3. **Write or refresh** `docs/roadmap.md` in the format of the reference:
   - **States from evidence**: an item whose pull request merged into `develop`
     (`gh pr list --state merged`, `git log origin/develop`) is `done`; one with an
     open branch or pull request is `in-progress`; a `planned` item whose `after:`
     items are all `done`, that has no open question and whose context is in the
     repository becomes `ready`. The current epic's state follows its items (the
     reference's table). Between refreshes the pull request that closes an item's
     issue (`Closes #<issue>`) sets its row `done` itself, and CI `Roadmap` fails it
     otherwise; a requirement whose items have all ended (`done` or `dropped`, one
     `done`) is `implemented` (af-requirements; CI `Roadmap` checks it). In core,
     `scripts/release.py prepare` sets the release Task's row `done`, and on a minor
     release the current epic's – the one write to this file outside this skill
     (core ADR-0076). `python3 scripts/ci/check_consistency.py` lists the rows, issues and
     `proposed` decisions that disagree with GitHub; the router's gate `consistency`
     blocks the stage move until they agree.
   - **Context in the repository** (core ADR-0044): a contributor who sees only
     the repository must be able to start a `ready` item. With an issue, its body
     (`gh issue view <n> --json body`) carries the sections of the reference's
     issue layout, each with content; without one, its row cites the context: an
     FR row (and its sources), an ADR, a spec or a file in `docs/`. A reference
     outside the repository – a `vault:` trace, a URL, a conversation – is never
     context. When it is missing, keep the item `planned`, name what is missing
     (what, why, scope, decisions, open questions) and propose in step 4 an issue
     that carries it. An item already `ready` whose issue lacks sections stays
     `ready`: name the missing sections and propose in step 4 to add them, or, when
     the repository holds nothing to write them from, to set the item back to
     `planned` with the missing context in Notes. Without `gh`, promote only items
     whose row cites context and say which issues were not read. CI `Roadmap`
     fails on a `ready` row without an issue that cites no context.
   - **Epics**: Now starts with the current epic's row. When it is `done` and the
     gate passes, move its row and its items unchanged to Done, and move the next
     epic from Next into Now with its items: user stories for new behaviour,
     tasks `T-<nn>` for other planned work. The P2 acceptance and the P3
     derivation are tasks of their epics (`af-prototype`, `af-derive-model`).
   - **Order**: for a prototype, a **walking skeleton** first (layout, navigation,
     one flow end to end on mocks), then Must stories by data dependency (a
     catalogue before what uses it), then Should; Could and uncertain
     requirements wait in Later as `deferred`.
   - **Change requests** (`docs/requirements/changes.md`): an item that no
     longer applies becomes `dropped` with the reason and the `CR-NNN`; new FR get
     items; IDs are never reused.
   - **Withdrawn work** (core FR-51, core ADR-0082; the router's withdrawal,
     `scripts/withdraw.py`): set each row the script listed `dropped`, with its record
     line `Withdrawn by @<login> (on behalf of <name>): <reason>` in Notes. For an
     epic, its `E` row and its unfinished rows; its `done` rows stay. Never set
     `dropped` on work merged into `develop` (the script refuses it): it ends `done`
     on what exists, or a revert comes as new work. The change goes in a small `docs/`
     pull request on the branch of the Task `Record the withdrawal of <subject>` the
     script opened (`Closes #<task>`; never a branch of the withdrawn issue, which the
     gate `withdrawn` stops), merged through `af-merge`; `dropped` wins over a live branch.
   - **New IDs**: take each new `E<n>`, `US-<nn>` or `T-<nn>` from
     `python3 scripts/next_id.py --kind E` (`US`, `T`) after `git fetch`: one above
     the highest on `develop`, in the working tree and in every open pull request
     (core ADR-0069); with parallel sessions, IDs for branches not pushed yet come
     from whoever coordinates them.
   Done when `python3 scripts/ci/check_roadmap.py` prints `[ok] Roadmap` and
   `python3 scripts/ci/check_doc_ids.py` passes.
4. **Propose issues** in one proposal: the current epic's issue when it has none,
   and the nearest items without one that are `ready` or held back in step 3 for
   missing context (the maintainer's yes names them, core FR-31), at most three; the sections to add to `ready` items'
   issues that lack them (`gh issue edit <n> --body-file …`); and, when the roadmap change
   goes in a pull request and no open Task carries it, the **planning Task** its branch takes
   (step 6), a task `T-<nn>` (the next ID, step 3) that names the change (`T-07 Move E4 into
   Now at P4`). Its row stands under the current epic, and the same pull request sets it
   `done`, since it closes the Task: every open Task but the deferred-findings and withdrawal
   Tasks has a row (`check_consistency.py`, drift `no-row`). For each new issue,
   the title `<ID> <item>`, the type (Epic, User Story for `US-`, Task for `T-`)
   and a body in the reference's issue layout, written from the repository and the
   maintainer's answers; what neither holds goes under Open questions, and an item
   with open questions stays `planned` until they are settled. A body stays within
   30,000 characters, the Jira description it becomes (core ADR-0102): paraphrase source
   material and link it instead of pasting it; `check_consistency.py` lists a longer one
   (drift `long-body`). An item that comes from
   an intake issue #N (an intake session on #N, or the maintainer names it) gets a body
   whose first line is `From #N` (`From <owner>/<repo>#N` across repositories), never a
   copy of the block between the `jira:` markers: `tracker-sync` then links its ticket
   "relates to" the intake ticket (core FR-57, core FR-53); one intake per item. Ask the maintainer once;
   on a yes, create the epic's issue first, then each item's:
   ```bash
   gh issue create --type Epic --title "E2 P2 acceptance of prototype v1" --body …
   gh issue create --type "User Story" --parent <epic issue> --title "US-05 …" --body …
   gh issue create --type Task --parent <epic issue> --title "T-01 …" --body …
   gh issue create --type Task --parent <epic issue> --title "T-02 Move E2 into Now at P2" --body …   # the planning Task
   ```
   and write each `#<number>` into its row; never a label in place of the type. When `gh` refuses a type because the
   repository's owner has none of that name, create that issue again without
   `--type` (same title) and tell the maintainer to set the types up
   (`docs/runbooks/issue-types.md` in core; core ADR-0043). When the maintainer
   declines the epic's issue, create the items' issues without `--parent`. With
   no yes, or `gh` unavailable, print the proposal and leave Issue as `–`. Done
   when every proposed issue exists or the maintainer declined it.
5. **Correct the issues**: the roadmap wins over GitHub (core ADR-0040). For each
   issue in Now (`gh issue view <n> --json issueType,parent`), list a wrong type or
   parent in step 4's proposal (or ask on its own when there is none) and, on the
   yes, fix it with `gh issue edit <n> --type … --parent <epic issue>`. A label
   that repeats the type (`bug`, `documentation`, `enhancement`) or a commit
   prefix in the title (`fix: …`) is corrected the same way (`--remove-label`,
   `--title`; core `docs/runbooks/issue-types.md`, "Filing an issue"). Bugs
   have no row and keep their own issues. Done when every Now issue has its type
   (when the owner has it), no such label and the epic as parent.
6. **Report** in the conversation, in the maintainer's language: the stage and
   its gate, the current epic and its Now items in order, the issues created or
   corrected, the open questions with their `decide-at`, and the next step
   (usually `af-grilling` at feature level for the first `ready` item;
   `af-prototype` for the P2 acceptance task). The roadmap change goes in a
   `docs/` pull request (lean path), together with the requirement change that
   caused it, before the work of a new `US-` or `T-` row starts: the router refuses a
   `feat/` branch whose item has no row on `develop`, and the row on `develop` gives the
   item its Jira ticket (core ADR-0109); a row that travels only with its work has none.
   It goes on the branch `docs/<task>-<slug>` of a **Task** issue: an open Task whose
   work is this change (the withdrawal's Task in step 3, a task row's own issue), or the
   planning Task of step 4; the description says `Closes #<task>` and `Refs #<epic issue>`.
   Never the epic's issue: CI `Issue type` refuses it, since a `docs/` branch takes only a
   Task (`process_rules.ALLOWED_TYPES`) and an epic is never worked on directly
   (core ADR-0040, core ADR-0043). Never the issue of an item the change only plans: a `Closes`
   would end that item, and CI `Roadmap` would demand its row `done`. Until the planning Task
   exists (no yes, or no `gh`), propose it, say that the branch will be
   `docs/<the Task's number>-<slug>`, and leave the change uncommitted in the working tree. Done when the
   maintainer has the stage, the gate and the next step.
