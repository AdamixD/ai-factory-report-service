#!/usr/bin/env python3
"""The head of a pull request is current with its base (CI `Base is current`, GR-GIT-005).

A pull request merges only when its head contains the current tip of its base branch. The
release pull request `develop → main` may instead hold the base tip's content: merging the two
(`git merge-tree --write-tree`) gives the head's tree, so the merged tree is the tree whose
checks ran (core ADR-0066). After every release `main` holds its release merge commit, which
`develop` never gets (pull requests into `develop` are squashed); updating `develop` with `main`
would push to `develop` without a pull request (GR-GIT-004, #290).

When `main` holds a hotfix whose twin `develop` later changed again, the merge conflicts although
`develop` holds everything `main` has (#635, core ADR-0111). The provenance proof shows it: L, the
last merge commit on `main`'s first-parent line, adds nothing `develop` lacks, and every commit
after L is a hotfix squash `fix: #N … (#PR)` whose twin `fix: #N …` is on `develop` (core ADR-0065,
core ADR-0085). The release then goes through a release branch `chore/<R>-release-vX.Y.Z → main`:
`develop`'s tip plus a merge of `main` whose tree is `develop`'s tip's tree
(`scripts/release.py release-branch`); it passes only when it contains both tips, has that tree
and the proof holds.

The merge train (`scripts/merge-pr.sh --release`) and CI run this one check.

Usage: check_base_is_current.py --base-ref NAME --head-ref NAME --base SHA --head SHA [--pr N]
                                [--develop REV]
`--develop` is `develop`'s tip for a release branch (default `origin/develop`).
Exit code 0 = current, 1 = behind (the message names the way out), 2 = usage or git error
(git 2.38 or later is needed for the release cases). Standard library only; products run it
with plain python3.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from typing import NamedTuple

RULE = "GR-GIT-005"
RELEASE = ("develop", "main")  # (head, base) of the release pull request, ADR-0002
RUNBOOK = "docs/runbooks/release.md"
# The release branch: the release-prep branch's name (process_rules.py RELEASE_BRANCH), as head into main (#635).
RELEASE_BRANCH = re.compile(r"^chore/([1-9][0-9]*)-release-v(\d+\.\d+\.\d+)$")
SCOPE = r"(?:\([a-z0-9][a-z0-9-]*\))?"
# The merge train squashes a hotfix as `<title> (#<pull request>)` (core ADR-0065); release.py HOTFIX_SUBJECT.
HOTFIX_SUBJECT = re.compile(rf"^fix{SCOPE}(!?): #([1-9][0-9]*) \S.* \(#([1-9][0-9]*)\)$")
# Its twin on develop: the squash of the fix/<N>-<slug> pull request (core ADR-0065, core ADR-0085).
TWIN_SUBJECT = re.compile(rf"^fix{SCOPE}!?: #([1-9][0-9]*) ")


class Failure(Exception):
    pass


class Proof(NamedTuple):
    """The provenance proof that `main` adds nothing `develop` lacks (#635)."""

    ok: bool
    reason: str  # why it fails, or "" when it holds
    lines: list[str]  # one line per hotfix and its twin


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def out(*args: str) -> str:
    result = git(*args)
    if result.returncode != 0:
        raise Failure(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def contains(base: str, head: str) -> bool:
    result = git("merge-base", "--is-ancestor", base, head)
    if result.returncode not in (0, 1):
        raise Failure(f"git merge-base --is-ancestor {base} {head} failed: {result.stderr.strip()} (fetch-depth: 0?)")
    return result.returncode == 0


def tree(rev: str) -> str:
    return out("rev-parse", f"{rev}^{{tree}}")


def adds_nothing(base: str, head: str) -> bool:
    """True when merging `base` into `head` gives `head`'s tree; False on other content or a conflict."""
    merged = git("merge-tree", "--write-tree", head, base)
    if merged.returncode not in (0, 1):
        raise Failure(f"git merge-tree --write-tree failed (git 2.38 or later?): {merged.stderr.strip()}")
    if merged.returncode == 1:  # a conflict: the base has content the head lacks
        return False
    return merged.stdout.splitlines()[0].strip() == tree(head)


def patch_id(sha: str) -> str:
    diff = out("diff-tree", "--patch", "--no-color", sha)
    result = subprocess.run(["git", "patch-id", "--stable"], input=diff + "\n", capture_output=True, text=True)
    if result.returncode != 0:
        raise Failure(f"git patch-id failed: {result.stderr.strip()}")
    return result.stdout.split()[0] if result.stdout.split() else ""


def find_twin(candidates: list[list[str]], issue: int, time: int, taken: set[str],
              subject: re.Pattern[str] = TWIN_SUBJECT) -> tuple[str, str] | None:
    """The twin of a hotfix of `issue` committed at `time` (core ADR-0065, core ADR-0085): the first of `candidates`
    (sha, commit time, subject of develop's commits, newest first) not in `taken`, committed no later than the hotfix,
    whose subject matches `subject` with that issue. release.py's notes pass their own `subject` (never `fix!:`)."""
    return next(((sha, text) for sha, when, text in candidates
                 if sha not in taken and int(when) <= time
                 and (found := subject.match(text)) and int(found[1]) == issue), None)


def provenance(develop: str, main: str) -> Proof:
    """L, the last merge commit on main's first-parent line, adds nothing develop lacks, and each commit after it is a
    hotfix squash with its twin on develop: the last `fix[(scope)][!]: #N` commit of `L..develop` (no merges, not taken
    by another hotfix) committed no later than the hotfix (#635, core ADR-0065, core ADR-0085)."""
    after: list[tuple[str, int, str]] = []  # (sha, commit time, subject) after L, newest first
    last_merge = ""
    for line in out("log", "--first-parent", "--format=%H %ct %P%x09%s", main).splitlines():
        fields, _, subject = line.partition("\t")
        sha, time, *parents = fields.split()
        if len(parents) > 1:
            last_merge = sha
            break
        after.append((sha, int(time), subject))
    if not last_merge:
        return Proof(False, f"main {main[:7]} has no merge commit on its first-parent line (no release merge)", [])
    if not adds_nothing(last_merge, develop):
        return Proof(False, f"main's last release merge {last_merge[:7]} adds content develop lacks", [])
    candidates = [line.split(" ", 2) for line in  # (sha, commit time, subject) of develop's commits, newest first
                  out("log", "--no-merges", "--format=%H %ct %s", f"{last_merge}..{develop}").splitlines()]
    taken: set[str] = set()
    lines: list[str] = []
    for sha, time, subject in reversed(after):
        match = HOTFIX_SUBJECT.match(subject)
        if match is None:
            return Proof(False, f"main holds {sha[:7]} ('{subject}') after its last release merge {last_merge[:7]}, "
                                "not the squash of a hotfix pull request ('fix: #<N> … (#<pull request>)')", lines)
        issue = int(match[2])
        twin = find_twin(candidates, issue, time, taken)
        if twin is None:
            return Proof(False, f"the hotfix {sha[:7]} ('{subject}') on main has no twin 'fix: #{issue} …' on develop "
                                "committed before it (core ADR-0065)", lines)
        taken.add(twin[0])
        same = "the same patch" if patch_id(sha) == patch_id(twin[0]) else "patches differ (resolved in its develop pull request)"
        lines.append(f"hotfix {sha[:7]} '{subject}' ↔ develop {twin[0][:7]} '{twin[1]}': {same}")
    return Proof(True, "", lines)


def release_message(base_ref: str, head_ref: str, base: str, proof: Proof) -> str:
    """The refusal of the release pull request develop -> main whose merge does not give develop's tree."""
    if proof.ok:
        return (f"{RULE} – merging {base_ref} {base[:7]} into {head_ref} conflicts, but {head_ref} holds all of "
                f"{base_ref} ({'; '.join(proof.lines) or 'no hotfix since the last release merge'}). Release from a "
                f"release branch chore/<R>-release-v<X.Y.Z>: {head_ref}'s tip plus one merge of {base_ref} with "
                f"{head_ref}'s tree, and its pull request into {base_ref} instead of this one. In core: "
                "scripts/release.py release-branch --issue <R> --version <X.Y.Z> "
                f"(core {RUNBOOK}, 'Release branch'); elsewhere: git switch -c chore/<R>-release-v<X.Y.Z> "
                f"origin/{head_ref} && git merge -s ours -m 'chore: #<R> merge main into the release v<X.Y.Z>' "
                f"origin/{base_ref}; never 'Update branch' here: it pushes to develop (#290).")
    return (f"{RULE} – {base_ref} {base[:7]} has changes {head_ref} lacks ({proof.reason}). Bring them to {head_ref} "
            f"through a pull request (fix/<N>-<slug> from {head_ref} that merges {base_ref}, through the "
            "merge train), then rerun; never 'Update branch' here: it pushes to develop "
            f"(#290, {RUNBOOK}).")


def check_release_branch(base_ref: str, head_ref: str, base: str, head: str, develop_rev: str) -> tuple[int, str]:
    """A release branch chore/<R>-release-vX.Y.Z -> main (#635): both tips, develop's tree, the proof."""
    resolved = git("rev-parse", "--verify", "--quiet", f"{develop_rev}^{{commit}}")
    if resolved.returncode != 0:
        raise Failure(f"cannot resolve develop's tip {develop_rev} (fetch develop, or pass --develop)")
    develop = resolved.stdout.strip()
    recreate = (f"recreate the branch from develop's tip: delete it, then scripts/release.py release-branch "
                f"({RUNBOOK}, 'Release branch')")
    if not contains(base, head):
        return 1, f"{RULE} – {head_ref} lacks {base_ref} {base[:7]} ({base_ref} moved); {recreate}."
    if not contains(develop, head):
        return 1, f"{RULE} – {head_ref} lacks develop {develop[:7]} (develop moved); {recreate}."
    if tree(head) != tree(develop):
        return 1, (f"{RULE} – the tree of {head_ref} {head[:7]} is not the tree of develop {develop[:7]}: a release "
                   f"branch carries exactly develop; {recreate}.")
    proof = provenance(develop, base)
    if not proof.ok:
        return 1, (f"{RULE} – {base_ref} {base[:7]} may hold changes develop lacks ({proof.reason}); bring them to "
                   f"develop through a pull request (fix/<N>-<slug> that merges {base_ref}), then recreate the "
                   f"release branch ({RUNBOOK}).")
    return 0, (f"{head_ref} contains {base_ref} {base[:7]} and develop {develop[:7]} with develop's tree; {base_ref} adds "
               f"nothing develop lacks: " + ("; ".join(proof.lines) or "no hotfix since the last release merge") + ".")


def check(base_ref: str, head_ref: str, base: str, head: str, pr: str, develop: str = "origin/develop") -> tuple[int, str]:
    if base_ref == RELEASE[1] and RELEASE_BRANCH.match(head_ref):
        return check_release_branch(base_ref, head_ref, base, head, develop)
    if contains(base, head):
        return 0, f"Head contains {base_ref} at {base[:7]}."
    if (head_ref, base_ref) == RELEASE:
        if adds_nothing(base, head):
            return 0, (f"{base_ref} {base[:7]} is ahead of {head_ref} only by commits that add nothing "
                       f"{head_ref} lacks (release merge commits); the merge gives the checked tree (ADR-0066).")
        return 1, release_message(base_ref, head_ref, base, provenance(head, base))
    return 1, (f"{RULE} – the branch is behind {base_ref} ({base[:7]}). Update it: "
               f"scripts/merge-pr.sh {pr or '<pr>'}.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-ref", required=True, help="the base branch")
    parser.add_argument("--head-ref", required=True, help="the head branch")
    parser.add_argument("--base", required=True, help="the base tip")
    parser.add_argument("--head", required=True, help="the head commit")
    parser.add_argument("--pr", default="", help="the pull request number, for the message")
    parser.add_argument("--develop", default="origin/develop",
                        help="develop's tip, for a release branch into main (default origin/develop)")
    args = parser.parse_args(argv)
    try:
        code, message = check(args.base_ref, args.head_ref, args.base, args.head, args.pr, args.develop)
    except Failure as exc:
        print(f"::error::{RULE}: {exc}", file=sys.stderr)
        return 2
    print(message if code == 0 else f"::error::{message}")
    return code


if __name__ == "__main__":
    sys.exit(main())
