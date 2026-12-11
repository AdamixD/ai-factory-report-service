# Repository state – `factory status` (schema 3)

`python3 scripts/factory_status.py [--json | --brief] [--offline] [--root <dir>]` prints one
JSON document with `--json` (core FR-60, core ADR-0033, core ADR-0099, core ADR-0101), the
analysis facts for the greeting with `--brief` (see Brief), and a short text summary
without either; `--format claude|copilot` prints the brief as a tool's start-hook output and never
fails (see Start hooks). Before it reads anything, the command line syncs the checkout (see Sync);
apart from that it never writes. It exits 0 whenever it could read the state (closed gates
and a failed sync are data) and 2 outside a git repository with `.factory/factory.yaml`. The
same state gives the same bytes: keys sorted, lists sorted or in rule order, no timestamps.
The router (`af-factory`) and the dashboard (F2.4) read this document; this file is its
definition, and a change of meaning bumps `schema` (2 since core US-45: `sync`, `work` and
the sync before the read; 3 since core US-48: `setup` and the gate `setup-incomplete`).

## Keys

| Key | Value |
|---|---|
| `schema` | `3` |
| `profile` | `kind` (`core` \| `product`), `product`, `stacks` (list) from `.factory/factory.yaml`; `provides` (the capabilities the stacks provide, such as `ui` and `api`, from `.factory/capabilities.json` written by `factory sync`; `null` when the file is missing or invalid, and then the stage list is the full one with the prototype, as CI `Roadmap` reads it; core ADR-0047); in a product also `core_commit` (`core.commit` of `.factory/factory.lock`: a SHA, `<sha>-dirty` when the product was created or synced from a dirty core working tree, or `unknown`; `null` without a readable lock; core has no lock and no key; #203 E-4); `setup_not_applicable` (the profile key `setup-not-applicable:`, a block of `  <step id>: <reason>` lines, as read – quotes and a trailing comment dropped; `{}` without it; core ADR-0101) |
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
| `github` | `available`; `reason` when not (`offline`, `gh` missing, not authenticated, an error, a timeout), or, with `available` true, when `gh issue view` of the branch issue failed (`issue` is then `null` and the issue gates do not run); `pull_request` of the current branch (`number`, `base`, `state` `open` \| `closed` \| `merged`, `checks` `success` \| `failure` \| `pending` \| `none`) or `null`; `open_pull_requests`, `open_issues` (counts, `null` when unavailable); `develop` (the workflow runs of `develop`'s newest pushed commit, from `gh run list --branch develop --event push`: `sha` (short), `checks` `success` \| `failure` \| `pending` \| `none`, or `null` with `reason` when the list could not be read, `failed` (the workflows that failed); `null` when GitHub is unavailable; core ADR-0099); `open_bugs` (open issues of type Bug, `null` when unavailable or `gh` lists no types); `open_deferred` (open issues whose title starts with `Deferred review findings of`, whatever their type, core ADR-0054; `null` when unavailable, never read as zero); `consistency` (the report of `scripts/ci/check_consistency.py`, core ADR-0076: `drift`, a list of `{"kind", "subject", "problem", "fix"}` with kind `row-behind` \| `issue-open` \| `no-row` \| `unparked` \| `setting`, and `skipped`, the rules it could not run; `null` offline or when GitHub could not answer – `consistency_reason` gives the reason when the check itself could not read GitHub or git, otherwise `reason` does; unknown is never read as no drift); `issue` of the branch (`number`, `type` name or `null`, `parent` number or `null`; `null` without a branch issue, when unavailable, or when `gh` lists no issue types – then `open_bugs` is `null` too and the issue gates do not run); `withdrawn` (the branch issue's withdrawal, core FR-51, core ADR-0082: `issue`, `signal` – `not-planned`, `dropped` (its row on `origin/develop`, never the branch's copy), `record` (a comment with `<!-- af-withdrawn -->`), or `intake-…` for the intake issue named by `From #M` on the first line of its body –, `detail`, `more` (further signals); `null` without a signal, on a `sync/` branch, offline, or when the run failed: unknown never blocks, and an intake issue that cannot be read is named in `reason`; `scripts/ci/withdrawal_rules.py`, which the merge train shares); `reopened` (open issues carrying the withdrawal record, `number` and `title`: an alarm; `null` when the search failed); `tracker` (the Jira overlay's bot, core FR-57, core spec 449: `null` without `external-tracker: jira` or when GitHub is unavailable; otherwise `run` – the latest finished run of the bot: of the latest 20 finished `tracker-sync.yml` runs, the first of an `issues`, `schedule` or `workflow_dispatch` event that was not cancelled (a relay run of a push or a pull request carries no report, core ADR-0110): `number`, `conclusion`, `event`, `branch`, `updated`, `url`, or `null` –, `mode`, `alarms` and `warnings` of its artifact `tracker-sync-report` (a `bootstrap` report's gaps count as alarms), each `null` when unknown, and `reason`: `no tracker-sync workflow`, `no finished tracker-sync run of the bot (…) among the latest 20`, `no report (…)` or the `gh` error; read by `scripts/tracker_read.py`) |
| `sync` | what the command line did to the checkout before the read (see Sync): `fetch` and `fast_forward`, each `{"result", "reason"}` – `fetch`: `done`, `skipped` (`offline`, `no remote origin`, `not run by this reader` – the dashboard's `collect()`) or `failed` (the error's first line, or the 20 s timeout); `fast_forward`: `done` (the reason counts the commits), `up-to-date` (with a reason when `develop` is ahead), `skipped` (`HEAD is detached`, the checkout is on another branch, uncommitted changes, no `origin/develop`, `the fetch did not run`, or the fetch's own reason) or `failed` (`develop` and `origin/develop` diverged, the merge failed); `develop` – `{"ahead", "behind"}` of the local `develop` against `origin/develop` after the sync, `null` when either is missing |
| `setup` | the setup list (core FR-60, core ADR-0101): the steps a repository needs after `factory init`, in the order the wizard `af-setup` walks them – `issue-types`, `sync-list`, `sync-app`, `actions-policy`, `rulesets`, `pages`, `jira`, `vscode` –, each `{"id", "state", "actor", "check", "runbook", "reason"}`: `state` `done` \| `todo` \| `n/a` \| `null` (unknown); `actor` `agent` \| `human` (who performs it; an agent step may still need the human's yes); `check` (one line: what is read); `runbook` (`<path>#<anchor>` in core's repository: products link to core's runbooks); `reason` (`null` only when `done`). See Setup |
| `work` | the work in progress (core FR-60, core ADR-0099), read only: `worktrees` (in `git worktree list` order: `path` – relative to the main worktree, the first entry, which is `.` –, `branch` – `null` when detached –, `head` (short SHA), `uncommitted` (lines of `git status --porcelain` there; `null` when the directory is missing), `current` (this checkout), `locked`, `prunable`); `branches` (`null` when the local branches could not be read; else the local branches except `develop` and `main`, sorted: `name`, `base` – `origin/<base>`, else `<base>`, of the branch type's base (`develop`; `main` for `hotfix`), `null` when neither exists –, `ahead`, `behind` (commits against `base`, `null` without one), `gone` (upstream gone), `worktree` (path or `null`), `pull_request` (the number of an open pull request from it, or `null`)); `pull_requests` (open pull requests, newest first: `number`, `title`, `head`, `base`, `draft`, `checks` as `pull_request.checks`, `behind` (the head's `behind` when it is a local branch, else `null`); `null` when GitHub was not read); `cleanup` (worktrees and local branches whose newest pull request is merged or closed and that `scripts/clean_merged.py` would remove – its rules, among the 200 most recent pull requests; nothing is deleted here: `branch`, `worktree` (path or `null`), `pull_request`, `state` `merged` \| `closed`; `null` when GitHub or that list was not read); `reason` (why `branches`, `pull_requests` or `cleanup` is `null`, the causes joined by `; `, else `null`) |

A review round **covers HEAD** when its SHA is an ancestor of HEAD and every
non-merge commit after it that is not on the base changes only `review.md` and the execution record
`usage.json` of its spec directory (core ADR-0096), and
every merge after it that is not on the base is git's own merge of its two
parents – no resolved merge
(the rule of CI `Review record`, core ADR-0071).

## Steps

The first matching row decides. The branch type never selects the lean path:
the changed paths do (core ADR-0019).

| `step` | When | `next` |
|---|---|---|
| `bootstrap` | a product without a commit (`branch.head` is `null`), without the remote `origin` (`branch.origin` is `false`), or without the remote-tracking `origin/develop` (the first push, runbook step 5, is missing; `origin/main` is not read – `af-setup` checks it; core #568) | `docs/runbooks/bootstrap.md`, which the maintainer follows once |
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
| `withdrawn` | `github.withdrawn` is set and the pull request is not merged (merged code wins: `done`) | `af-factory`: stop on this branch; `af-pr` and `af-merge` refuse it (core ADR-0082) |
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
named in Stage). On `develop` or `main` (step `no-feature`) with a `setup` step `todo`, the first entry after the
alarms resumes the setup at the first `todo` step: `af-setup` when the wizard is installed
(`skills/af-setup/SKILL.md`, `.claude/skills/af-setup/SKILL.md` or `.github/skills/af-setup/SKILL.md`), otherwise
that step's `runbook` (core ADR-0101); step `bootstrap` and work branches keep their own `next`. On every step, with `github.tracker.alarms` not empty, an entry `af-factory` is the first of `next`, before the step's own entries (the count and the first alarm; core ADR-0081, core FR-57), and with a run whose report cannot be read, an entry that its alarms are unknown; then, with `github.develop.checks` `failure`, an entry `af-factory` naming the failed workflows (a red `develop`, core ADR-0099). With `github.reopened` not empty, an entry `af-factory` comes first among the entries beside the next work:
the alarm names the reopened withdrawn issues (their work stays withdrawn, core ADR-0082). With `github.tracker.warnings` not empty, an entry `af-factory` names their count and the first.
With `github.open_bugs` above zero, an entry names them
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

## Sync

Only the command line syncs (`main()`); `collect()`, which the dashboard calls every minute,
never does (core ADR-0062, core ADR-0099):

1. `--offline`: nothing; both `skipped` with `offline`. No remote `origin`: both `skipped`.
2. `git fetch --prune --quiet origin` with a 20 s timeout and `GIT_TERMINAL_PROMPT=0`, on any
   branch (it moves only remote-tracking refs, which `work` reads). A failure is `failed`
   with the reason, never an exit code; the fast-forward is then `skipped`.
3. The fast-forward runs only when `develop` is checked out, `origin/develop` exists and
   `git status --porcelain` prints nothing (untracked files count): behind only →
   `git merge --ff-only --quiet origin/develop` (`done`); not behind → `up-to-date`; ahead
   and behind → `failed` (diverged), nothing merged. Otherwise `skipped` with the reason;
   no local branch and no file changes.

## Setup

The state of each step, first match wins (core ADR-0101):

1. `setup-not-applicable` names the step → `n/a`, `marked n/a: <reason>`.
2. The step does not apply here → `n/a`: `sync-list` in core; `actions-policy` when no workflow of
   `.github/workflows/` is triggered by `pull_request_target` (comments ignored); `jira` without
   `external-tracker: jira`; `pages` without `.github/workflows/dashboard.yml` (the managed dashboard workflow,
   core spec 547); `vscode` when `agents:` lacks `copilot` (an absent `agents:` means both tools,
   core ADR-0087). `sync-list` and `sync-app` in a product without `core.repository` in `.factory/factory.lock`
   are `null` (core cannot be read).
3. GitHub was not read (offline, `gh` unavailable, `gh repo view` failed) or the step's read failed → `null`
   with the reason. Unknown never closes the gate.
4. The check, through `gh` (values of secrets and variables are never read, only their names):
   - `issue-types`: `api graphql` `repository.issueTypes` – `done` when Task, Bug, User Story and Epic are
     enabled, else `todo` naming the missing ones (core ADR-0043).
   - `sync-list` (a product): core's `.github/sync-products.json` on `develop` (`api repos/<core>/contents/…`)
     lists the repository (`nameWithOwner`, case ignored).
   - `sync-app`: in core, the variable `SYNC_APP_CLIENT_ID` and the secret `SYNC_APP_PRIVATE_KEY` exist; in a
     product, of core's 10 newest `product-sync.yml` runs the completed ones are read newest first (at most 5
     job lists) until one has the job `Sync <owner>/<repo>`: `done` when that job succeeded, `todo` when it did
     not or no run has it ("dispatch a dry run", `docs/runbooks/sync-app.md` section 4).
   - `actions-policy`: the repository's Actions policies (`api … actions/policies?has_parents=true` and each
     active one): `done` when an active `restrict_action_events` rule allows `pull_request_target` and none
     leaves it out, else `todo`.
   - `rulesets`: `api …/rulesets?includes_parents=true` and each active branch ruleset: `done` when `main` and
     `develop` are covered (`~ALL`, `refs/heads/<branch>`, or `~DEFAULT_BRANCH` for the default branch, and not
     excluded); HTTP 403 or 404 → `n/a` (the plan offers no rulesets, core ADR-0089); else `todo`, with the
     runbook `docs/runbooks/merge-train.md#rulesets` (the administrator runs `scripts/setup_rulesets.py`,
     core spec 467).
   - `pages` (core spec 547, core ADR-0062): a repository whose `visibility` (from the same `repo view`) is not
     `PUBLIC` → `n/a` ("a private repository never publishes to Pages", "an internal repository …" for an internal
     one); `api repos/<repo>/pages`: HTTP 404 →
     `todo` "Pages is off", a `build_type` other than `workflow` → `todo` "Pages builds from a branch, not GitHub
     Actions"; then `api …/environments/github-pages`: HTTP 404, no branch policy or protected branches →
     `done`; custom branch policies (`api …/deployment-branch-policies`) without one matching `develop` →
     `todo` "the environment github-pages does not let develop deploy"; an answer that is not a site or an
     environment → `null`. Runbook
     `docs/runbooks/product-sync.md#the-dashboard-on-pages`; the agent runs the setting after the yes.
   - `jira`: the Environment `jira`'s deployment branch policies hold `develop` and `main` and its secrets hold
     `JIRA_TOKEN`; HTTP 404 → `todo` (no Environment). Gaps in the Jira project stay tracker-sync's alarms.
5. `vscode` with `copilot` is read on this machine, without `gh` (core spec 466): the default profile's VS Code
   user settings of `Code` and `Code - Insiders` (JSON with comments). `done` when the allowlist
   `chat.tools.terminal.autoApprove` holds `/^git status\b/` as `true` (the block of core's
   `docs/runbooks/vscode-copilot.md`), the allowlist is on and neither Allow all nor
   `chat.tools.global.autoApprove` is set – one edition is enough; no settings file → `n/a`; otherwise `null`
   with the first edition's cause. Never `todo`: the fact is per machine, the gate per repository.

The setup costs at most 13 `gh` calls plus one per active Actions policy and per active branch ruleset, and
three for `pages` (the third only with custom branch policies), and none
for a step decided by rules 1, 2 and 5. They run
inside `read_github`, so the dashboard's cached reader caches them (core ADR-0062).

## Start hooks

`--format claude|copilot` (core ADR-0090, core spec 464) implies `--brief` and prints one JSON object:
Claude Code `{"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": <text>}}`,
Copilot `{"additionalContext": <text>}` (`{}` when the hook input on stdin has `source: "resume"`).
`<text>` is one header line saying the state was read offline by the start hook, then the brief; on
any error the header and `State not read: <message>`. It always exits 0. The start hooks pass
`--offline`; the router still reads `--json` at its first run, which syncs and reads GitHub.

## Brief

`--brief` prints one fact per line, each only when it has content, in this order: `Sync:`;
`Alarm:` (tracker-sync's alarms or their unknown state, a red `develop`, reopened withdrawn issues; they are left out of `Next:`); `Develop checks: unknown (…)` when GitHub answered but the runs of `develop` could not be read;
`Here:` (the checkout's branch, step and uncommitted changes); `Work:` (each other local
branch: ahead and behind its base, upstream gone, open pull request, worktree and its
uncommitted changes; detached and prunable worktrees); `Pull request:` (each open one:
head, checks, draft, behind); `Clean up:`; `Work not read: …` (`work.reason`); `Bugs:`;
`Deferred findings:`; `Decisions:`; `Setup:` (`<n> step(s) todo – first: <id> (<actor>): <reason> (<runbook>)`;
with no `todo` step, GitHub available and a step `null`, `unknown (<id>: <reason>)`; and `setup-not-applicable
names unknown step(s) …` for an id that is no step); `Gate …`; `Stage:` only when a gate with `blocks: stage`
is closed; `Epic:` only when `issue-parent-mismatch` or `not-in-roadmap` is closed; `Next:`
(the other entries of `next`); `GitHub: unavailable (…)`. The router builds the greeting
from these facts (core FR-59, `GR-CHAT-001`).

## Gates

| `id` | `blocks` | When |
|---|---|---|
| `setup-incomplete` | `new-work` | a `setup` step is `todo` (products and core, core ADR-0101): the reason names the number of `todo` steps and the first with its actor, reason and runbook; `n/a` and `null` never close it |
| `incoming-sources` | `new-work` | a product has files in `docs/sources/incoming/` (hidden files such as `.DS_Store` do not count) |
| `base-missing` | `pr` | neither `origin/<base>` nor `<base>` exists, or it has no merge base with HEAD (a shallow clone): `branch.path`, `feature` and the review are `null` and the step is `no-base` |
| `not-lean` | `pr` | a `docs/` branch changes paths outside `docs/` and `specs/` without a new spec directory (it needs the full path) |
| `spec-artefacts` | `pr` | CI `Spec artefacts` will fail: the commits change a spec directory that exists on the base or a file directly under `specs/`, or a new spec directory lacks `spec.md`, `plan.md` or `tasks.md` or a filled `## Sources`, or there is more than one (`spec_problems` in `check_spec_artifacts.py`, read from the working tree) |
| `roadmap-invalid` | `new-work` | `roadmap.errors` is not empty |
| `clarification-due` | `specify` | `roadmap.due` is not empty |
| `not-in-roadmap` | `specify` | a `feat/` branch whose issue no roadmap item on `develop` names (a row only on the branch does not count), or `develop` without `docs/roadmap.md` (products and core, core ADR-0044, core ADR-0109) |
| `review-missing` | `pr` | every task is checked and no round covers HEAD |
| `review-blocking` | `pr` | the covering round has open P0/P1 findings |
| `issue-type-mismatch` | `pr` | the branch issue has a type its branch type does not take (`feat` → User Story or Task; `fix`, `hotfix` → Bug; `docs`, `chore`, `refactor`, `spike`, `sync` → Task; `ALLOWED_TYPES`, core ADR-0040); an issue without a type passes (core ADR-0043); needs `gh` |
| `issue-parent-mismatch` | `pr` | a branch issue that is a Now item, while Now's epic has an issue, has another parent or none (products and core); needs `gh` |
| `checks-failing` | `merge` | the open pull request's checks report `failure` |
| `withdrawn` | `pr` | `github.withdrawn` is set: the branch issue's work is withdrawn (core FR-51, core ADR-0082); the reason names the signal and the record |
| `withdrawn-merge` | `merge` | the same, for the merge; the merge train refuses it on its own too (`scripts/merge-pr.sh`) |
| `deferred-findings` | `stage` | `github.open_deferred` above zero (products and core): `af-roadmap` does not move the stage until each finding is fixed, closed with a reason, or moved to a named item of the next stage (core ADR-0054, core ADR-0059) |
| `consistency` | `stage` | `github.consistency.drift` is not empty (products and core, core ADR-0076): each drift names its fix; a closed item issue with its row not ended, an ended row with its issue open, an open Task or User Story without a row, a `proposed` ADR, FR, NFR or CR that no open row cites, or the repository setting that deletes merged head branches turned off. In core `scripts/release.py prepare` runs the same check and refuses, so the gate also stands for the release |
