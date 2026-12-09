#!/usr/bin/env python3
"""The head of a pull request is current with its base (CI `Base is current`, GR-GIT-005).

A pull request merges only when its head contains the current tip of its base branch. The
release pull request `develop → main` may instead hold the base tip's content: merging the two
(`git merge-tree --write-tree`) gives the head's tree, so the merged tree is the tree whose
checks ran (core ADR-0066). After every release `main` holds its release merge commit, which
`develop` never gets (pull requests into `develop` are squashed); updating `develop` with `main`
would push to `develop` without a pull request (GR-GIT-004, #290).

The merge train (`scripts/merge-pr.sh --release`) and CI run this one check.

Usage: check_base_is_current.py --base-ref NAME --head-ref NAME --base SHA --head SHA [--pr N]
Exit code 0 = current, 1 = behind (the message names the way out), 2 = usage or git error
(git 2.38 or later is needed for the release case). Standard library only; products run it
with plain python3.
"""

from __future__ import annotations

import argparse
import subprocess
import sys

RULE = "GR-GIT-005"
RELEASE = ("develop", "main")  # (head, base) of the release pull request, ADR-0002


class Failure(Exception):
    pass


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def contains(base: str, head: str) -> bool:
    result = git("merge-base", "--is-ancestor", base, head)
    if result.returncode not in (0, 1):
        raise Failure(f"git merge-base --is-ancestor {base} {head} failed: {result.stderr.strip()} (fetch-depth: 0?)")
    return result.returncode == 0


def adds_nothing(base: str, head: str) -> bool:
    """True when merging `base` into `head` gives `head`'s tree; False on other content or a conflict."""
    merged = git("merge-tree", "--write-tree", head, base)
    if merged.returncode not in (0, 1):
        raise Failure(f"git merge-tree --write-tree failed (git 2.38 or later?): {merged.stderr.strip()}")
    if merged.returncode == 1:  # a conflict: the base has content the head lacks
        return False
    tree = git("rev-parse", f"{head}^{{tree}}")
    if tree.returncode != 0:
        raise Failure(f"git rev-parse {head}^{{tree}} failed: {tree.stderr.strip()}")
    return merged.stdout.splitlines()[0].strip() == tree.stdout.strip()


def check(base_ref: str, head_ref: str, base: str, head: str, pr: str) -> tuple[int, str]:
    if contains(base, head):
        return 0, f"Head contains {base_ref} at {base[:7]}."
    if (head_ref, base_ref) == RELEASE:
        if adds_nothing(base, head):
            return 0, (f"{base_ref} {base[:7]} is ahead of {head_ref} only by commits that add nothing "
                       f"{head_ref} lacks (release merge commits); the merge gives the checked tree (ADR-0066).")
        return 1, (f"{RULE} – {base_ref} {base[:7]} has changes {head_ref} lacks. Bring them to {head_ref} "
                   f"through a pull request (fix/<N>-<slug> from {head_ref} that merges {base_ref}, through the "
                   "merge train), then rerun; never 'Update branch' here: it pushes to develop "
                   "(#290, docs/runbooks/release.md).")
    return 1, (f"{RULE} – the branch is behind {base_ref} ({base[:7]}). Update it: "
               f"scripts/merge-pr.sh {pr or '<pr>'}.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-ref", required=True, help="the base branch")
    parser.add_argument("--head-ref", required=True, help="the head branch")
    parser.add_argument("--base", required=True, help="the base tip")
    parser.add_argument("--head", required=True, help="the head commit")
    parser.add_argument("--pr", default="", help="the pull request number, for the message")
    args = parser.parse_args(argv)
    try:
        code, message = check(args.base_ref, args.head_ref, args.base, args.head, args.pr)
    except Failure as exc:
        print(f"::error::{RULE}: {exc}", file=sys.stderr)
        return 2
    print(message if code == 0 else f"::error::{message}")
    return code


if __name__ == "__main__":
    sys.exit(main())
