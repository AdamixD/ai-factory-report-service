# Repository state – `factory status` (schema 1)

`python3 scripts/factory_status.py --json [--offline] [--root <dir>]` prints one
JSON document (core FR-22, core ADR-0033). Without `--json` it prints a short text summary.
It never writes, exits 0 whenever it could read the state (closed gates are data)
and 2 outside a git repository with `.factory/factory.yaml`. The same state gives
the same bytes: keys sorted, lists sorted or in rule order, no timestamps. The
router (`af-factory`) and the dashboard (F2.4) read this document; this file is
its definition, and a change of meaning bumps `schema`.

## Keys

| Key | Value |
|---|---|
| `schema` | `1` |
| `profile` | `kind` (`core` \| `product`), `product`, `stacks` (list) from `.factory/factory.yaml`; `provides` (the capabilities the stacks provide, such as `ui` and `api`, from `.factory/capabilities.json` written by `factory sync`; `null` when the file is missing or invalid, and then the stage list is the full one with the prototype, as CI `Roadmap` reads it; core ADR-0047); in a product also `core_commit` (`core.commit` of `.factory/factory.lock`: a SHA, `<sha>-dirty` when the product was created or synced from a dirty core working tree, or `unknown`; `null` without a readable lock; core has no lock and no key; #203 E-4) |
| `stage` | `current` (`P0a` … `P5` in a product, `KM2` … `KM5` in core, or `null`), `gate`, `done_when` from Stage of `docs/roadmap.md`; `reason` when `current` is `null` (`no docs/roadmap.md`, an invalid Current) |
| `roadmap` | `present`; `errors` (the messages of `check_roadmap.py`); `ready` (Now's user stories and tasks in state `ready`, never the epic: `id`, `issue` number or `null`); `epic` (Now's epic row, the current epic: `id`, `issue` number or `null`, `state`; `null` when Now has none or several); `due` (`needs-clarification` items whose `decide-at` stage is at or before Current: `id`, `decide_at`) |
| `sources` | `registered` (rows of `docs/sources/README.md`), `incoming` (paths under `docs/sources/incoming/`); `null` in core |
| `requirements` | `accepted` (FR rows `accepted`, `implemented` or `verified`), `proposed` (FR rows) |
| `decisions` | decisions waiting for the maintainer (core ADR-0069), in core and products: `adrs` (IDs `ADR-NNNN` of files in `docs/adr/` whose frontmatter `status` is `proposed`, sorted), `requirements` (IDs of FR and NFR rows whose Status cell is `proposed`, in register order); empty lists when none |
| `branch` | `name` (`null` when detached), `type` and `issue` from `<type>/<issue>-<slug>` (the rules of `scripts/ci/process_rules.py`; else `null`), `base` (the branch it is made from: `develop`; `main` for `hotfix`), `target` (the base of its next or open pull request: `develop`; `null` for `spike` and without a work branch; for `hotfix` `main` once GitHub shows a merged pull request into `develop` for the same issue, else `develop` – also offline – reached through `fix/<N>-<slug>`, core ADR-0065), `head` (short SHA, `null` before the first commit), `origin` (`true` when the remote `origin` exists), `uncommitted` (lines of `git status --porcelain`), `changed` (the number of paths the branch's commits change against the merge base) and `path`: `lean` when every such path is under `docs/` (a `docs/` branch without commits yet too), else `full` – the rule of CI `Spec artefacts` (`classify` in `check_spec_artifacts.py`, core ADR-0019); uncommitted files never change `path`; `changed` and `path` are `null` for `spike`, `sync`, without a work branch, and when the base branch or its merge base with HEAD is not available locally |
| `feature` | `null`, or for a branch whose `path` is `full` with a new spec directory – one the branch's commits add (what CI `Spec artefacts` sees) or one in the working tree that is not on the merge base, whatever its name; the first in sorted order when there are several – read from the working tree, so files just written count: `directory`; `artefacts` (`spec`, `plan`, `tasks`, `review`: booleans); `tasks` (`done`, `total` checkboxes of `tasks.md`); `review` (`null` without `review.md`, else `round`, `covers_head`, `blocking`: IDs of open P0/P1 findings of the last round) |
| `step` | see Steps |
| `next` | ordered list of `{"run", "why"}`: a skill (`af-*`), a Spec Kit command (`speckit-*`), a shell command, or for step `bootstrap` the runbook the maintainer follows, and one sentence |
| `gates` | list of `{"id", "blocks", "reason"}`, sorted by `id`; see Gates |
| `github` | `available`; `reason` when not (`offline`, `gh` missing, not authenticated, an error, a timeout), or, with `available` true, when `gh issue view` of the branch issue failed (`issue` is then `null` and the issue gates do not run); `pull_request` of the current branch (`number`, `base`, `state` `open` \| `closed` \| `merged`, `checks` `success` \| `failure` \| `pending` \| `none`) or `null`; `open_pull_requests`, `open_issues` (counts, `null` when unavailable); `open_bugs` (open issues of type Bug, `null` when unavailable or `gh` lists no types); `open_deferred` (open issues whose title starts with `Deferred review findings of`, whatever their type, core ADR-0054; `null` when unavailable, never read as zero); `issue` of the branch (`number`, `type` name or `null`, `parent` number or `null`; `null` without a branch issue, when unavailable, or when `gh` lists no issue types – then `open_bugs` is `null` too and the issue gates do not run) |

A review round **covers HEAD** when its SHA is an ancestor of HEAD and every
non-merge commit after it that is not on the base changes only `review.md`, and
every merge after it that is not on the base is git's own merge of its two
parents – no resolved merge
(the rule of CI `Review record`, core ADR-0071).

## Steps

The first matching row decides. The branch type never selects the lean path:
the changed paths do (core ADR-0019).

| `step` | When | `next` |
|---|---|---|
| `bootstrap` | a product without a commit (`branch.head` is `null`) or without the remote `origin` (`branch.origin` is `false`) | `docs/runbooks/bootstrap.md`, which the maintainer follows once |
| `no-feature` | on `develop` or `main` | by evidence, below |
| `no-feature` | detached, or a branch outside `<type>/<issue>-<slug>` | `speckit-specify` (its hook creates the branch) |
| `spike` | `spike/` | `af-adr`, `af-requirements` (never merged) |
| `sync` | `sync/` | `af-merge` |
| `no-base` | a work branch whose base (`origin/<base>`, `<base>`) or merge base with HEAD is not available locally | `git fetch origin <base>`, or `git fetch --unshallow origin <base>` without a merge base |
| `done` | the branch's pull request is merged | `af-factory` (on `develop`) |
| `lean` | `branch.path` is `lean`, whatever the branch type | `af-pr`; in a product without `docs/roadmap.md`, first the steps `develop` would name (the P0 step the branch is in, #203 C-6) |
| `specify` | no feature directory | `af-grilling`, `speckit-specify` |
| `clarify-plan` | `spec.md` only | `speckit-clarify`, `speckit-plan` |
| `tasks` | no `tasks.md` | `speckit-tasks` |
| `analyze-implement` | no task checked | `speckit-analyze`, `speckit-implement` |
| `implement` | a task open | `speckit-implement` |
| `review` | no round covers HEAD, or it has open P0/P1 | `af-code-review` |
| `hotfix-develop` | `hotfix/`, review passes, `branch.target` `develop`, no open pull request | `git switch -c fix/<N>-<slug> && git merge origin/develop`, then `af-pr` on `fix/<N>-<slug>` (the hotfix branch never takes `develop`, core ADR-0065); when a pull request of issue N into `develop` is open, `af-merge` on it; when GitHub cannot answer, the `why` names the error |
| `hotfix-main` | `hotfix/`, review passes, `branch.target` `main`, no open pull request | `af-pr` (into `main`, title `fix: #N …`), then `af-merge` with `--hotfix` |
| `pr` | no open pull request (or GitHub unavailable) | `af-pr` |
| `merge` | open, checks `success` | `af-merge` (`--hotfix` for a `hotfix/` branch) |
| `ci` | open, checks `failure` (`af-code-review` after the fix), `pending` or `none` (`gh pr checks <n> --watch`) | |

`no-feature` on `develop` or `main`: core → no roadmap: `af-roadmap`; otherwise as a
product from "roadmap errors" on, with due items settled by `af-grilling` at epic
level (core ADR-0044). Product → files in `incoming/`:
`af-intake`; no roadmap: no registered source
`af-intake`, no accepted FR: with `proposed` FR rows `af-requirements` (the
maintainer accepts or changes the named rows; grilling is done), with none
`af-grilling` + `af-requirements`, else `af-roadmap`; roadmap errors: `af-roadmap`; due items: `af-grilling` (product
level) + `af-roadmap`; a ready item: `af-grilling` for the first one (`af-prototype`
for a task at P2, the acceptance); else `af-roadmap` (refresh, or pass the gate
named in Stage). With `github.open_bugs` above zero, an entry names them
(`gh issue list --search "type:Bug" --state open`), and with `github.open_deferred`
above zero, a last entry names the deferred review findings
(`gh issue list --search "Deferred review findings of in:title" --state open`; due
at the next stage move, core ADR-0059); in both cases the maintainer decides whether one
goes first. Core names both entries too. Then, with `decisions` not empty, an entry
`af-adr` for the `proposed` ADRs and one `af-requirements` for the `proposed` rows (named,
never a gate, core ADR-0069), in a product without `docs/product.md` an entry
`af-grilling` (product level: write it in a small `docs/` pull request, core ADR-0022), and
in a product whose `core_commit` ends in `-dirty` a last entry `factory sync --pr` (the next
product sync from a release tag records a clean revision; never a gate, #203 E-4).

Clarify and analyze leave no file: `next` names them, the state cannot prove they
ran (core ADR-0019 leaves that to review).

## Gates

| `id` | `blocks` | When |
|---|---|---|
| `incoming-sources` | `new-work` | a product has files in `docs/sources/incoming/` (hidden files such as `.DS_Store` do not count) |
| `base-missing` | `pr` | neither `origin/<base>` nor `<base>` exists, or it has no merge base with HEAD (a shallow clone): `branch.path`, `feature` and the review are `null` and the step is `no-base` |
| `not-lean` | `pr` | a `docs/` branch changes paths outside `docs/` and `specs/` without a new spec directory (it needs the full path) |
| `spec-artefacts` | `pr` | CI `Spec artefacts` will fail: the commits change a spec directory that exists on the base or a file directly under `specs/`, or a new spec directory lacks `spec.md`, `plan.md` or `tasks.md` or a filled `## Sources`, or there is more than one (`spec_problems` in `check_spec_artifacts.py`, read from the working tree) |
| `roadmap-invalid` | `new-work` | `roadmap.errors` is not empty |
| `clarification-due` | `specify` | `roadmap.due` is not empty |
| `not-in-roadmap` | `specify` | a `feat/` branch whose issue no roadmap item names, or a repository without `docs/roadmap.md` (products and core, core ADR-0044) |
| `review-missing` | `pr` | every task is checked and no round covers HEAD |
| `review-blocking` | `pr` | the covering round has open P0/P1 findings |
| `issue-type-mismatch` | `pr` | the branch issue has a type its branch type does not take (`feat` → User Story or Task; `fix`, `hotfix` → Bug; `docs`, `chore`, `refactor`, `spike`, `sync` → Task; `ALLOWED_TYPES`, core ADR-0040); an issue without a type passes (core ADR-0043); needs `gh` |
| `issue-parent-mismatch` | `pr` | a branch issue that is a Now item, while Now's epic has an issue, has another parent or none (products and core); needs `gh` |
| `checks-failing` | `merge` | the open pull request's checks report `failure` |
| `deferred-findings` | `stage` | `github.open_deferred` above zero (products and core): `af-roadmap` does not move the stage until each finding is fixed, closed with a reason, or moved to a named item of the next stage (core ADR-0054, core ADR-0059) |
