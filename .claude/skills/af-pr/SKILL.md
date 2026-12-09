---
name: af-pr
description: "Prepare and, on the maintainer's yes, open a pull request: review gate, conventional title, description from the template, local checks. Use when asked to open, create or prepare a pull request, or to ship or hand in a finished branch."
---

# af-pr

Every change reaches `develop` (and a hotfix then `main`) through a pull request
(core ADR-0002, core ADR-0065). This skill prepares it so CI passes and the record is complete
(core NFR-07, core NFR-10, core ADR-0019, core FR-46). It opens the pull request only on an explicit
yes and never merges: merging is a separate approval through `af-merge`.

## Steps

1. **Branch and base.** Read the branch name `<type>/<issue>-<slug>` (GR-GIT-003)
   and the base from `python3 scripts/factory_status.py --json`: the open pull
   request's `github.pull_request.base`, else `branch.target`; do not restate it.
   On `develop` or `main` itself, stop: the change needs a work branch. Run
   `git fetch origin <base>`. A `hotfix/<N>-<slug>` branch takes two pull requests,
   `develop` first (core ADR-0006, core ADR-0065):
   - `branch.target` `develop`: the hotfix branch never takes `develop`. Create
     `git switch -c fix/<N>-<slug> hotfix/<N>-<slug> && git merge origin/develop`
     (a clean merge needs no new review round; resolved conflicts need a round
     of `af-code-review`, technical `base merge` on the full path, core ADR-0071) and run this
     skill on `fix/<N>-<slug>`: base `develop`, `Closes #<N>`.
   - `branch.target` `main` (a pull request into `develop` for issue N is merged):
     the pull request from `hotfix/<N>-<slug>` into `main`, `Refs #<N>` and the
     merged `develop` pull request named; `af-merge` merges it with `--hotfix`.
2. **Path.** Lean when the range `origin/<base>...HEAD` changes only `docs/`
   (core ADR-0019; in core also the root `CHANGELOG.md`, core NFR-10); full otherwise, with the spec directory `specs/<feature>/` the
   branch adds.
3. **Title.** `<type>: #<issue> <description>` from the branch (core NFR-07,
   GR-GIT-001): the type and issue from the branch name, the description in the
   imperative, lowercase, without a trailing period, at most about 70 characters.
   A change that is breaking for the repository's consumers (core ADR-0074; for core
   the products that sync it, for a product its API clients, its data in production
   and its operators) gets `!` after the type (`feat!: #12 …`, GR-GIT-008) and a
   sentence in "What and why" on what a consumer does about it. When
   `check_breaking.py` flags a signal that is not breaking, keep the title and add
   the line `Not breaking: <reason>` to the description instead (GR-GIT-009).
   The release-prep pull request of core (on `chore/<issue>-release-vX.Y.Z`)
   is titled `chore(release): #<issue> vX.Y.Z` (core ADR-0060). Both pull requests
   of a hotfix are titled `fix: #<N> <description>` (`hotfix:` is no commit type).
4. **Description** from `.github/pull_request_template.md`: start with
   `Closes #<issue>` (a release prep of core: `Refs #<issue>`, because the release
   issue closes after the tag, `docs/runbooks/release.md`; a hotfix into `main`: `Refs #<N>`), drop the HTML comments, keep the headings. Draft it before
   the review: on the lean path the review checks it against the diff (core spec 057 FR-003).
   - Full path: `Spec: \`specs/<feature>/\``, then one or two sentences per
     section; "How it was checked" names the checks run and, after step 5, the
     review round (`Review: round <n> at <sha>, verdict <verdict>`).
   - Both paths: when the branch adds an ADR or a requirement row with status
     `proposed`, a line `Waiting for the maintainer: ADR-…, FR-… (proposed)`
     names them (core ADR-0069); it never holds the pull request back.
   - Lean path: `Spec: lean path`, and fill every section: what and why, the IDs,
     the decisions (Q → A, or `None`), how it was checked. This description is
     the record; the merge train writes it into the squash commit body. After
     step 5 it ends "How it was checked" with the line
     `Review: round <n> at <sha>, verdict <verdict>` exactly: CI `Review record`
     reads it (core ADR-0041).
5. **Review gate.** Full path: run `python3 scripts/factory_status.py --json
   --offline` and read `feature.review`: `covers_head` is the rule of CI `Review
   record` (clean merges, commits of the base and commits that change only
   `review.md` keep a round valid; a merge with resolved conflicts or an edit does
   not, core ADR-0071). When it is `false` or `feature.review` is `null`, run
   `af-code-review` first. Lean path: run `af-code-review` with the draft description of step 4
   as its input, unless it already reviewed this HEAD and this draft in this
   session. Then:
   - Open P0 or P1 findings in the last round: **stop**. List them and say that
     they need fixes (then a new round) or the maintainer's explicit override; an
     open P1 may also move to a Bug, on the maintainer's yes, through
     `af-code-review` ("Overrides and bugs", core ADR-0056). A P1 cannot be
     deferred. A finding about the lean description is fixed in the draft, then
     reviewed again.
   - Every `bug: #<n>: …` status (full path: any round; lean path: the review
     summary): run `gh issue view <n> --json number,issueType,state`. When the
     issue does not exist or its type is not Bug, **stop**: name the finding and
     the issue, and say that the issue must be a Bug through `af-triage` (or the
     finding fixed or overridden) before the pull request (core ADR-0034,
     core ADR-0056). CI cannot check this (no network).
   - An override counts only when the maintainer gives it in this conversation,
     for named findings, with a reason. Full path: record it in the round as
     `overridden: <reason>` with the reason copied verbatim, in the language the
     maintainer used (not translated or rephrased; core ADR-0037), commit `review.md` alone
     (`chore: #<issue> record override of <IDs>`), and continue. Lean path: write
     it into the review summary of the description, with the reason verbatim.
   - When the last round passes (`pass with remarks`) with P2 or P3 findings the
     author does not fix now: create one issue for them,
     `gh issue create --type Task --title "Deferred review findings of #<issue>"`
     with a table of those findings, and set their status to `deferred: #<new>`
     (core ADR-0041). When the story's issue has a parent epic
     (`gh issue view <issue> --json parent`), add `--parent <epic>`: the findings
     show in the epic's progress and fall due at the product's next stage move
     (core ADR-0054). Full path: in the last round and in every narrow round –
     every review round after the third and every technical round (its new P2
     and P3 findings are not fixed in this pull request, core ADR-0056,
     core ADR-0071) – then commit `review.md` alone
     (`chore: #<issue> defer review findings to #<new>`); lean path: in the review
     summary. A P3 may stay `open` (knowingly dropped); a P2 may not. A finding
     the author fixes now needs a delta round (`af-code-review`); after review
     round 3 only P0 and P1 findings are fixed.
   - Complete the description: full path, the review line; lean path, the review
     summary under "How it was checked" (verdict, axes, findings and their status,
     overrides with their reasons) and the `Review:` line.
6. **Checks.** Run, from the repository root:
   - `python3 scripts/ci/check_commits.py --title "<title>" --range origin/<base>..HEAD`
   - `python3 scripts/ci/check_breaking.py --title "<title>" --base origin/<base> --body-file <description file>`
     (into `develop`, when the script exists)
   - `python3 scripts/ci/check_spec_artifacts.py --base origin/<base> --head-branch "<branch>"`
   - `PR_BODY="$(cat <description file>)" python3 scripts/ci/check_review_record.py --base origin/<base> --head-branch "<branch>"`
     (when the script exists; on the lean path it reads the description from
     `PR_BODY`).
   Fix what fails (a commit message is fixed only with the maintainer's consent,
   since that rewrites history) and run them again.
7. **Show and ask.** Show the title, the description, the path, the review
   verdict and the check results, then ask whether to push and open the pull
   request. Continue only on an explicit yes given in this conversation for this
   draft; a yes to an earlier draft or to something else does not count.
8. **Push and open.** `git push -u origin <branch>`, then
   `gh pr create --base <base> --head <branch> --title "<title>" --body-file <file>`
   (a ready pull request, never `--draft`). Write the body to a temporary file.
9. **Report** the pull request URL and the next step: when CI is green, merge
   through the merge train with `af-merge`. Do not merge, and do not enable
   auto-merge.

## Gotchas

- Never push to `develop` or `main`, never force push, never open a pull request
  without the yes of step 7.
- A commit after the review (other than `review.md` or a clean merge of the
  base) needs a new round; CI `Review record` fails otherwise. A merge of the base
  with resolved conflicts needs a round. On the full path that round, and the
  round after a CI fix that follows a passing round, is a technical round
  (`base merge` or `ci`); the lean path has no technical rounds (core ADR-0071).
- The title becomes the squash subject: it must pass `check_commits.py` exactly
  as shown.
