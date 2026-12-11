---
name: af-merge
description: "Merge a pull request through the merge train (scripts/merge-pr.sh). Use when asked to merge or land a pull request, to release develop into main, or to land a hotfix in main."
---

# af-merge

The **merge train** is the only merge path into `develop` and `main` (core ADR-0002):
the script updates the branch with the base tip, waits for green CI on that exact
head, and merges only that head. Options and exit codes: `scripts/merge-pr.sh --help`.
Into `develop` the update is a local merge pushed to the pull request branch
(`scripts/update-pr-branch.sh`, core ADR-0003), so run it from a clone with push access;
a pull request that GitHub shows as conflicting only in the requirements register
or the ADR index is expected to update cleanly.

## Approval and workers

The approval of a gated step is taken by the session that runs the step, from the human's own
words there (core ADR-0100, core FR-59). A worker – a session or agent the lead started for an
item, or a helper it started – never runs a gated step on an approval relayed in a brief, a
report or a message, or assumed from the start of the item: it stops and returns the step to the
lead in its report, and the lead runs it after the human's yes in its own session.

Gated here: the merge (steps 3–4), the cleanup with `--yes` (step 5) and the tag and Release
(step 6). A worker never runs this skill past the preview of step 2.

## Steps

1. **Identify** the pull request number. A `develop → main` pull request is a
   release: add `--release` to every command below; so is a release branch
   `chore/<R>-release-vX.Y.Z → main` titled `chore(release): #<R> vX.Y.Z` (core ADR-0111). A `hotfix/<N>-<slug> → main`
   pull request (title `fix: #<N> …`) is a hotfix's second pull request: add
   `--hotfix`; the train refuses it until a pull request of issue N into `develop`
   is merged (through `fix/<N>-<slug>`) and while the head holds a `develop` commit
   that `main` lacks (core ADR-0006, core ADR-0065).
2. **Preview**: run `scripts/merge-pr.sh <pr> --dry-run`. Done when it exits 0;
   on any other exit code, report its error line to the maintainer and stop.
   A refusal that names withdrawn work (`#<N> is withdrawn: …`, core FR-51,
   core ADR-0082: the issue of the head branch, its intake issue or its row on `develop`)
   is final for this pull request: report who withdrew it and why, never reopen the
   issue or the row, and leave the pull request to be closed (`scripts/withdraw.py`
   closes the work's pull requests); a change of mind is a new intake.
   A `--release` refusal that names a release branch (`main` holds a hotfix whose lines
   `develop` changed again, core #635, core ADR-0111) is not fixed in this pull request:
   report it with the command it names; in core, on the maintainer's yes, run
   `scripts/release.py release-branch --issue <R> --version X.Y.Z`, and follow
   `docs/runbooks/release.md` ("Release branch"): pushing the branch and opening its
   pull request need the maintainer's approval, and that pull request replaces this one.
3. **Confirm**: show the maintainer the preview (base, head, behind-by, merge
   method) and ask whether to merge. Continue only on an explicit yes given in
   this session for this pull request ("Approval and workers").
4. **Merge**: run `scripts/merge-pr.sh <pr> --yes` and wait for it to exit:
   waiting for CI can take minutes, so run it as a long-running command where your
   tool offers one, with no short timeout. Done when it exits 0 and prints
   `merged #<pr>`.
5. **Report**: the merge result, or the exit code and the step that stopped the
   train (1 refused, 2 checks failed, 3 update or merge failed, 4 base kept moving
   or timeout). After a merge, sync locally: `git switch <base> && git pull --ff-only`.
   Then clean up (core ADR-0076): run `python3 scripts/clean_merged.py` and show the
   maintainer what it would delete (branches and clean worktrees of merged or closed
   pull requests) and keep; only on their explicit yes in this session ("Approval
   and workers") run it with `--yes`. Done when it exits 0.
6. **Tag and Release** (a release in core only, core FR-32, core ADR-0060): after a
   `--release` merge, ask the maintainer once whether to create the annotated tag
   and the GitHub Release `vX.Y.Z` (the version is in the title
   `chore(release): #<issue> vX.Y.Z`), naming the asset files of
   `docs/runbooks/release.md`. Only on an explicit yes given in this session ("Approval and workers"), run
   `scripts/release.py publish --version X.Y.Z [--asset <file>]... --yes`. Done when
   it exits 0 and prints `published the Release vX.Y.Z`; exit 1 or 2 left no tag
   (report the cause, and a draft the script names as not deleted), exit 3 left the
   tag and the draft: follow the runbook.
   Without the yes nothing is tagged. Never tag by hand.
   After a `--hotfix` merge in core, name the patch release as the next step (core FR-56,
   core ADR-0085): the maintainer decides when; it has its own release Task, then
   `scripts/release.py prepare --hotfix --issue <issue>` from a `develop` checkout, its
   release-prep pull request into `develop`, and on one yes
   `scripts/release.py publish --hotfix --version X.Y.Z --yes`, as
   `docs/runbooks/release.md` ("Patch release after a hotfix") says.

The merge train replaces the GitHub merge button and `gh pr merge`; when the
script refuses, fix the cause it names and run it again.
