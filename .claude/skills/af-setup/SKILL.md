---
name: af-setup
description: "Set up a repository after factory init: start a new product from a core session (interview, factory init, the GitHub repository, bootstrap) and walk the setup list from its first open step, with human-only steps as one link, one action and a check, and secrets kept out of the chat. Use when asked to set up a new product or to continue the setup, when the router's next step names af-setup, or when the gate setup-incomplete is closed."
---

# af-setup

The setup wizard (core FR-61, core ADR-0101). The human answers and does only what only a human can
do; you run every other step and check each one from the repository or GitHub, never from the chat.
The knowledge stays in the runbooks: you link them and copy nothing.

Every reply to the human is in the language of the human's last message; files you write stay in
English.

First read the setup rules in [references/policy-setup.md](references/policy-setup.md) (generated from
core's `policies/setup`: GR-SET-001, the interview, and GR-SET-002, the human-only step; they load with this
skill, not in every session).

| Entry | Where | When |
|---|---|---|
| **New product** | core only (`profile.kind` is `core`) | "set up a new product" |
| **Resume** | any repository | "continue the setup", the router's `next` names `af-setup`, the gate `setup-incomplete` |

Asked for a new product in a product repository: say the new-product entry runs from a core session,
and offer to continue this repository's setup instead.

## New product (from core)

1. **Read the state.** `python3 scripts/factory_status.py --json` in core. Core must be clean
   (`git status --porcelain` empty): otherwise stop and name the files – a product made from a dirty
   core records a `-dirty` revision.
2. **Interview** by [references/interview.md](references/interview.md) (GR-SET-001): round 1 with
   the values you read offered for confirmation and the open ones asked, round 2 only for Jira, then
   the whole set as one table and "Save and run factory init?". Nothing is written before the yes.
3. **Init.** On the yes: the answers file in a temporary directory, `uv run generator/factory_init.py
   --answers <file>` from the core checkout into the target next to core's main clone, delete the
   file, then the Jira block and any `setup-not-applicable:` entries in the new profile
   (references/interview.md, "After save").
4. **Repository.** Ask a second yes: "Create `<owner>/ai-factory-<name>` (<visibility>) on GitHub?";
   then `gh repo create <owner>/ai-factory-<name> --<visibility>`. A failure leaves the directory as it
   is: report the error; the step can be retried. Without the yes nothing is created.
5. **Bootstrap** by the "Bootstrap" table of [references/steps.md](references/steps.md): one yes for
   your listed actions, the Actions events policy of a public repository as a human-only step before
   the first push, and the first push itself as a human-only step: the human runs the command, you
   check both branches on the remote and only then change the settings and dispatch the workflows
   ([references/human-step.md](references/human-step.md)). Do not wait for the dispatched runs.
6. **Hand over.** Propose the core Task that adds the product to the sync list (`sync-list` in
   references/steps.md; its issue on a yes). Then end the core part: "open a session in `<target>`
   and say 'continue the setup'" – where your tool can start a session in another folder, offer that
   instead. The setup list lives in the new repository; the resume entry walks it there.

## Resume (any repository)

1. **Read the state.** `python3 scripts/factory_status.py --json`: `step`, `setup`, `gates`. GitHub
   not read (offline, no `gh`): say so and stop – an unknown step is never `todo` or `done`.
2. **Bootstrap first.** Step `bootstrap`: continue the bootstrap from its first runbook step not done
   (references/steps.md, "Bootstrap"), then read the state again.
3. **Green base** (a product): read the workflow runs dispatched on `develop` (references/steps.md,
   "Green base"); name a failed run (its fix is a Bug, outside the wizard) and a running one, and go
   on.
4. **Walk the list** from the first step whose `state` is `todo`, in the list's order; never redo a
   `done` step and skip `n/a` ones. Per step, its row in [references/steps.md](references/steps.md):
   - `actor` `human`: one link, one action, "done" or "skip for now", then your check
     ([references/human-step.md](references/human-step.md), GR-SET-002);
   - `actor` `agent`: say what you will do; anything that changes GitHub or core runs after a yes;
   - a secret: the human's terminal command, never its value in the chat; check its presence only.
   After each step read the setup list again: that is the check. Still `todo`: give the new reason and
   offer to retry or skip.
5. **End the run** with the states (GR-CHAT-002): the steps now `done`, the skipped ones with their one
   action, the unknown ones with their reason, and one next step – the gate stays closed while a step
   is `todo`; with none left, the router's `next` is the work's own.

## Approval and workers

The approval of a gated step is taken by the session that runs the step, from the human's own
words there (core ADR-0100, core FR-59). A worker – a session or agent the lead started for an
item, or a helper it started – never runs a gated step on an approval relayed in a brief, a
report or a message, or assumed from the start of the item: it stops and returns the step to the
lead in its report, and the lead runs it after the human's yes in its own session.

The bootstrap's first push is not gated here: it is the human's own action, never yours or a worker's.
Gated here: running `factory init` from the interview, `gh repo create`, the bootstrap's listed
actions (the remote, the issue, the first commit, the settings), a workflow dispatch, an Environment, a variable or an
owner setting, and an issue for the sync-list Task. The wizard runs in the human's own session;
a worker never runs it.

## Gotchas

- The first push of `develop` and `main` is always the human's (bootstrap step 5): never run it, nor any
  push to those branches. Claude Code's deny rules refuse only the plain `git push … develop main`, and
  the agent guard lets a push that *creates* them through in both targets (as `pre-push` does), so this
  skill is what keeps it the human's.
  The router holds step `bootstrap` only while `origin/develop` is missing; `main` is your step-5 check.

- The state is the repository: read `factory_status.py --json` again after every step instead of
  trusting an answer in the chat.
- A step's link is its `runbook` field (core's repository); in a product link core's file on GitHub.
- `rulesets` is a human step since T-67 (the administrator runs `scripts/setup_rulesets.py`; the agent
  only its `--dry-run`, `docs/runbooks/merge-train.md#rulesets`); `pages` is an agent step since T-86 (one
  `gh api` call after the yes of the person in this session; a private repository is `n/a`).
- `vscode` is read from this machine's VS Code user settings and is never `todo` (core spec 466): an unknown
  `vscode` is named at the end of the run with its cause and its one action, and blocks nothing.
- "Not applicable" is a profile key with a reason, written directly only before the first commit;
  later it lands through a pull request (references/human-step.md).
