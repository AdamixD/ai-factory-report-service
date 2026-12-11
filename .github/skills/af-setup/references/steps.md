# The steps

Per step: who acts, the one action, what needs the human's yes, and the check. The knowledge stays in
the runbooks; link them, never copy them (core ADR-0101). A step's `runbook` field of the setup list
is `<path>#<anchor>` in core's repository: in core link the file itself, in a product
`https://github.com/<core>/blob/develop/<path>#<anchor>` (`<core>` is `core.repository` of
`.factory/factory.lock`). "Yes" means the human's yes in this session ("Approval and workers" of
`SKILL.md`). The check is always the setup list read again (`python3 scripts/factory_status.py --json`).

## Bootstrap (new product, before the setup list)

The product's own `docs/runbooks/bootstrap.md`, from the new directory; run its commands, link its step
numbers. Ask **one** yes for the agent's actions below (steps 2–4 and 6–7), naming each action and the
repository, and name step 5 as the human's own:

| Runbook step | Who | What |
|---|---|---|
| 2 – remote | agent | `origin` with the protocol `gh` is set up for (the runbook's command) |
| 2 – secret scanning | agent | public only: secret scanning and push protection on, before any push |
| 2 – Actions events policy | human | public only, **before the push**: one link (`https://github.com/<owner>/<repo>/settings/actions`, Policies) and one action (the policy `allowed-events` with the values the runbook names); check: the runbook's `gh api … actions/policies` read |
| 3 – bootstrap issue | agent | a Task "Bootstrap the repository" |
| 4 – first commit, `main` | agent | `chore: #<n> create the product with factory init`, then `main` from it |
| 5 – first push | human | one action ([human-step.md](human-step.md)): the human types `! git -C <target> push -u origin develop main` in the Claude Code prompt (elsewhere the same command without `!` in their own terminal); you never run it, in any target (GR-GIT-004) – Claude Code's deny rules refuse only its plain form `git push … develop main`, and the agent guard and the `pre-push` hook let a push that creates both branches through in both targets, so only this rule keeps it the human's; check: below |
| 6 – settings | agent | only after step 5's check: default branch `develop`, delete merged head branches; close the bootstrap issue |
| 7 – green base | agent | only after step 5's check: dispatch every `workflow_dispatch` workflow once on `develop`; do not wait |

**Step 5's check.** On "done": `git -C <target> ls-remote --heads origin develop main`. Both `refs/heads/develop`
and `refs/heads/main` listed → `git -C <target> fetch origin`, then steps 6 and 7 under the same yes. A branch
missing → name it, change nothing, and offer to retry (the same command) or skip. "Skip for now" ends the
bootstrap at step 5 with the command as the one open action; steps 6–7 wait for it. The router reports step
`bootstrap` while the product lacks `origin/develop` (it does not read `main`: that is this check's).

A product found in step `bootstrap` (the resume entry): read what already happened – a remote (`git remote`),
the repository on GitHub (`gh repo view`), a commit on `develop`, the remote branches
(`git ls-remote --heads origin develop main`) – and continue from the first runbook step not done, with the same
one yes for the agent's actions that remain; a remote without both branches resumes at step 5, the human's.

## Green base (resume entry in a product, first)

`gh run list --branch develop --event workflow_dispatch --limit 20 --json name,status,conclusion,databaseId`:
a failed run is reported with its name (its fix is a Bug for `af-triage`, outside the wizard); a run still in
progress is named, and the wizard goes on with the steps. Nothing dispatched yet and the product just
bootstrapped: dispatch them (runbook step 7) after a yes.

## Setup steps

| `id` | Actor | One action | Needs a yes | Check |
|---|---|---|---|---|
| `issue-types` | human | the human widens the `gh` token in their own terminal: `gh auth refresh -h github.com -s user` (an organisation: `-s admin:org`); link: `docs/runbooks/issue-types.md` section 2 | the agent then renames Feature to User Story and creates Epic with the runbook's sections 3–4 (owner settings change) | four types enabled |
| `sync-list` | agent | **in core**: propose the core Task "Add `<owner>/<repo>` to the sync list" (its issue on a yes); it goes the normal way (a worker, a `chore/` branch, a minimal spec; `docs/runbooks/sync-app.md` section 4). **In a product**: the one action for the human is "in a core session, ask to add this repository to the sync list"; never edit core from here | the issue | core's sync list on `develop` names the repository |
| `sync-app` | human | **in a product**: link `https://github.com/settings/installations` (an organisation owner: `https://github.com/organizations/<owner>/settings/installations`; `type` of `gh api users/<owner>`), action "Configure `ai-factory-sync` → Repository access → add `<repo>` → Save" (`docs/runbooks/sync-app.md` section 2). **In core**: the variable `SYNC_APP_CLIENT_ID` (a value, given in the chat) and the secret `SYNC_APP_PRIVATE_KEY` (the human's terminal: `gh secret set SYNC_APP_PRIVATE_KEY --repo <core> < <file>.pem`; section 3) | in a product: dispatching core's `product-sync.yml` with the current release tag, `product` = the repository, `dry_run` true (section 4); in core: setting the variable | in a product the dry run's job `Sync <repo>` succeeded (wait for the run, then read); in core both names exist |
| `actions-policy` | human | link `https://github.com/<owner>/<repo>/settings/actions` → Policies; action: the policy `allowed-events` as `docs/runbooks/product-sync.md` "Core sync on a public repository" names it (a repository setting no agent changes) | – | an active policy allows `pull_request_target` |
| `rulesets` | human | the repository administrator, in the repository root on an up-to-date `develop`: `uv run --no-project --with pyyaml==6.0.4 python scripts/setup_rulesets.py`; link: `docs/runbooks/merge-train.md#rulesets` (core ADR-0089). The agent may run the same command with `--dry-run` first (read only, no yes needed) and show the required checks and the plan; a plan without rulesets makes the step `n/a` | – (the agent never runs it without `--dry-run`) | an active ruleset covers `main` and `develop` |
| `pages` | agent | a public repository's dashboard on Pages (core spec 547, core ADR-0062): `gh api --method POST repos/<owner>/<repo>/pages -f build_type=workflow` (`--method PUT` with the same field when the reason is "Pages builds from a branch"); for "the environment github-pages does not let develop deploy", one link (`https://github.com/<owner>/<repo>/settings/environments`, `github-pages`) and one action for the human: add `develop` to its deployment branches; link: `docs/runbooks/product-sync.md#the-dashboard-on-pages` | the agent's command (a repository setting): the yes of the person in this session, never one relayed by another session or a worker (core ADR-0100) | Pages builds from GitHub Actions and `github-pages` lets `develop` deploy; a private repository is `n/a` |
| `jira` | human | the token: the human sets `JIRA_TOKEN` in their own terminal, `gh secret set JIRA_TOKEN --env jira --repo <owner>/<repo>` (`references/human-step.md`, "Secrets"); the service account and its token come from `docs/runbooks/jira-overlay.md` sections 1–2 | the agent creates the Environment `jira` and its branch policies `develop` and `main` (section 3), and sets `JIRA_USER` (not a secret) with the value the human gives | the Environment, both branch policies and the secret's name |
| `vscode` | human | each human who works with Copilot in VS Code, on their own machine: paste the block of `docs/runbooks/vscode-copilot.md` section 2 into the VS Code user settings (Command Palette → Preferences: Open User Settings (JSON)) and keep Manual permissions (section 1); link: `docs/runbooks/vscode-copilot.md#2-the-allowlist`. Never `todo`: an unknown state names its cause (the entry missing, the allowlist off, a blanket approval, a file that cannot be parsed), named at the end of the run | – (the agent never edits user settings) | `done` in the setup list, read on this machine |

A step whose `state` is `n/a` is skipped silently; one that is `null` (unknown) is named with its reason and
never treated as `todo` or `done`.
