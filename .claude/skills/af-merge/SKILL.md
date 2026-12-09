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

## Steps

1. **Identify** the pull request number. A `develop → main` pull request is a
   release: add `--release` to every command below. A `hotfix/<N>-<slug> → main`
   pull request (title `fix: #<N> …`) is a hotfix's second pull request: add
   `--hotfix`; the train refuses it until a pull request of issue N into `develop`
   is merged (through `fix/<N>-<slug>`) and while the head holds a `develop` commit
   that `main` lacks (core ADR-0006, core ADR-0065).
2. **Preview**: run `scripts/merge-pr.sh <pr> --dry-run`. Done when it exits 0;
   on any other exit code, report its error line to the maintainer and stop.
3. **Confirm**: show the maintainer the preview (base, head, behind-by, merge
   method) and ask whether to merge. Continue only on an explicit yes given in
   this session for this pull request.
4. **Merge**: run `scripts/merge-pr.sh <pr> --yes` in the background (waiting for
   CI can take minutes). Done when it exits 0 and prints `merged #<pr>`.
5. **Report**: the merge result, or the exit code and the step that stopped the
   train (1 refused, 2 checks failed, 3 update or merge failed, 4 base kept moving
   or timeout). After a merge, sync locally: `git switch <base> && git pull --ff-only`.
6. **Tag and Release** (a release in core only, core FR-32, core ADR-0060): after a
   `--release` merge, ask the maintainer once whether to create the annotated tag
   and the GitHub Release `vX.Y.Z` (the version is in the title
   `chore(release): #<issue> vX.Y.Z`), naming the asset files of
   `docs/runbooks/release.md`. Only on an explicit yes given in this session, run
   `scripts/release.py publish --version X.Y.Z [--asset <file>]... --yes`. Done when
   it exits 0 and prints `published the Release vX.Y.Z`; exit 1 or 2 left no tag
   (report the cause, and a draft the script names as not deleted), exit 3 left the
   tag and the draft: follow the runbook.
   Without the yes nothing is tagged. Never tag by hand.

The merge train replaces the GitHub merge button and `gh pr merge`; when the
script refuses, fix the cause it names and run it again.
