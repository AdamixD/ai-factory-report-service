# Runbook: bootstrap after `factory init`

Run once by the **maintainer**, in a repository that `factory init` has just created
(`develop` without a commit, `core.hooksPath scripts/hooks`). Until it is done,
`python3 scripts/factory_status.py` reports step `bootstrap` and names this file:
no branch, intake or grilling before it. Agents prepare the commands; the maintainer
runs the ones that create the repository, push or change settings. The first push is
the only direct change to `develop` and `main` (GR-GIT-004, ai-factory-core ADR-0042).

1. **Review** what init wrote: `git status`, `.factory/factory.yaml` (product, `ui`,
   stacks), `.specify/memory/constitution.md`.
2. **GitHub repository**, empty, as the remote `origin`. Choose the visibility first
   (ai-factory-core ADR-0046): **ask the maintainer**, do not assume – no product file
   records it yet; product grilling writes the answer under Constraints in
   `docs/product.md` at P0b.
   - `--public`: a pilot, which holds fictitious data only (no real customer, supplier,
     recipe or personal data in sources, fixtures or issues). Public repositories run
     GitHub Actions without a monthly cap.
   - `--private`: every other product (a real product decides on its own; ADR-0046 does
     not apply). Private repositories of a free account share a monthly quota of
     Actions minutes.
   ```bash
   gh repo create <owner>/<repository> --public    # pilot, fictitious data only
   gh repo create <owner>/<repository> --private   # any other product
   ```
   Add the remote with the protocol `gh` is set up for, so the first push works on a machine
   without SSH keys for GitHub (#320):
   ```bash
   if [ "$(gh config get git_protocol -h github.com)" = ssh ]; then field=sshUrl; else field=url; gh auth setup-git; fi
   git remote add origin "$(gh repo view <owner>/<repository> --json "$field" --jq ".$field")"
   ```
   The repository is empty; the history that step 5 pushes is only the first commit of
   `factory init`, so there is nothing older to scan (ADR-0046). **Secret scanning** (ai-factory-core ADR-0057): a
   public repository turns on secret scanning and push protection before any push, so
   GitHub refuses a push that carries a known provider key. A private repository on
   GitHub Free has neither; the CI job `Secrets` (GR-SEC-001, GR-SEC-002) is then its only
   check.
   ```bash
   gh api -X PATCH repos/<owner>/<repository> --input - <<'JSON'
   {"security_and_analysis": {"secret_scanning": {"status": "enabled"}, "secret_scanning_push_protection": {"status": "enabled"}}}
   JSON
   gh repo view <owner>/<repository> --json visibility --jq .visibility   # PUBLIC for a pilot
   ```
   **Actions events policy**, before the first push (ai-factory-core #307): GitHub blocks
   `pull_request_target` on a public repository without one, so `Core sync` would never start
   and the merge train would refuse every pull request. In the repository: Settings →
   Actions → **Policies** → New policy, name `allowed-events`, enforcement **Active**, all
   workflows, rule **Restrict events** allowing `push`, `pull_request`, `pull_request_target`,
   `schedule` and `workflow_dispatch`. Check it:
   ```bash
   gh api -H "X-GitHub-Api-Version: 2026-03-10" "repos/<owner>/<repository>/actions/policies?has_parents=true" --jq '.policies[] | [.name, .enforcement] | @tsv'
   ```
3. **Bootstrap issue**, so the first commit carries an issue number (GR-GIT-001):
   ```bash
   gh issue create --repo <owner>/<repository> --type Task --title "Bootstrap the repository" \
     --body "First commit from factory init, main and develop, default branch."
   ```
   The kind of an issue is its type, never a label (GR-GIT-007). Only when `gh` refuses the
   type because the owner has no issue types: the same command without `--type` (core
   `docs/runbooks/issue-types.md`, "Filing an issue").
4. **First commit** on `develop`, then `main` from the same commit (a release
   `develop → main` needs a common history); `<n>` is the issue of step 3:
   ```bash
   git add -A
   git commit -m "chore: #<n> create the product with factory init"
   git branch main
   ```
5. **First push** of both branches. The `pre-push` hook lets a push *create*
   `develop` and `main` on a remote that lacks them; every later push to them is
   refused, so changes arrive only through pull requests and `af-merge`:
   ```bash
   git push -u origin develop main
   ```
6. **Settings**: default branch `develop`, so pull requests target it by default;
   close the bootstrap issue:
   ```bash
   gh repo edit <owner>/<repository> --default-branch develop
   gh issue close <n> --repo <owner>/<repository> --comment "Bootstrapped."
   ```
7. **Green base**: the merge train refuses to merge into a base whose CI is not green, and
   the first push starts no workflow (seen on every product so far, #320). Start every
   workflow that has `workflow_dispatch` once on `develop`, wait for each and fix a failure
   before anything else; on this commit only, the train counts these dispatched runs
   (ai-factory-core spec 327):
   ```bash
   for wf in .github/workflows/*.yml; do
     if grep -q '^  workflow_dispatch:' "$wf"; then gh workflow run "${wf##*/}" --ref develop; fi
   done
   gh run list --branch develop --event workflow_dispatch
   gh run watch <run id>   # each run of the list
   ```
8. **Check**: `python3 scripts/factory_status.py` no longer reports `bootstrap`;
   follow its `Next` (usually `af-intake`). Every clone after this one runs
   `git config core.hooksPath scripts/hooks` once (`AGENTS.md`, Setup).
