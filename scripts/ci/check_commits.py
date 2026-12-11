#!/usr/bin/env python3
"""Commit message and branch name check (constitution VIII, NFR-13, GR-GIT-001, GR-GIT-003).

Subjects follow Conventional Commits with the GitHub issue number:
`<type>[(scope)][!]: #<issue> <description>`, e.g. `feat: #12 add router`.

Checked: the pull request title (`--title`; the merge train makes it the squash
subject on develop) and the subject of every non-merge commit in `--range`
(merge commits come from the merge train's branch update and are skipped).
`Co-Authored-By` is not checked: whether an agent contributed is not knowable
from the commit.

The title, with `--head-branch`, also follows its head (GR-GIT-001, spec 380): its type is one
the branch type allows (`process_rules.TITLE_TYPES`: feat/ feat or fix; fix/ fix, ci, test or
build; chore/ chore, ci, test or build; docs/ docs; refactor/ refactor; hotfix/ fix; sync/ and
spike/ chore; head develop chore), its only scope is `chore(release)`, required on a release
head (`chore/<N>-release-vX.Y.Z`, `develop`) and refused elsewhere, and a description longer
than 70 characters warns without failing. Without `--head-branch` only the scope is checked.
The branch's commits keep the syntax check alone: they are squashed into the title.

`--head-branch` checks the pull request branch (GR-GIT-003): `<type>/<issue>-<slug>`
with a branch type, the issue number not padded and a lowercase kebab-case slug in
which a version keeps its dots (`chore/204-release-v0.2.0`); a sync branch from core is
`sync/<issue>-core-vX.Y.Z` (core ADR-0064). `develop` is accepted as the head of the release
pull request into `main`. The branch rules come from scripts/ci/process_rules.py.

Usage: check_commits.py [--title TEXT] [--range BASE..HEAD] [--head-branch NAME]
Exit code 0 = ok, 1 = problems found, 2 = usage or git error. Standard library only.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from process_rules import BRANCH, BRANCH_TYPES, RELEASE_HEAD, title_problems  # noqa: E402

TYPES = ("build", "chore", "ci", "docs", "feat", "fix", "perf", "refactor", "revert", "style", "test")
SUBJECT = re.compile(rf"^({'|'.join(TYPES)})(?:\(([a-z0-9][a-z0-9-]*)\))?!?: #[1-9][0-9]* (\S.*)$")
EXAMPLE = "feat: #12 add router"
TITLE_DESCRIPTION_LIMIT = 70  # characters after `#<issue> `; longer warns (spec 380 FR-005)


def check_subject(subject: str) -> str | None:
    """Return an error message, or None when the subject is valid."""
    if SUBJECT.match(subject):
        return None
    return f"GR-GIT-001 – not '<type>[(scope)][!]: #<issue> <description>' (e.g. '{EXAMPLE}'; types: {', '.join(TYPES)})"


def check_title(title: str, head_branch: str | None) -> tuple[list[str], list[str]]:
    """(errors, warnings) of a pull request title on its head branch (GR-GIT-001, spec 380)."""
    if msg := check_subject(title):
        return [msg], []
    match = SUBJECT.match(title)
    title_type, scope, description = match.group(1), match.group(2), match.group(3)
    head = None if head_branch is None or check_branch(head_branch) else head_branch
    errors = [f"GR-GIT-001 – {problem}" for problem in title_problems(title_type, scope, head)]
    warnings = []
    if len(description) > TITLE_DESCRIPTION_LIMIT:
        warnings.append(f"the description has {len(description)} characters, more than {TITLE_DESCRIPTION_LIMIT};"
                        " shorten it (GR-GIT-001)")
    return errors, warnings


def check_branch(name: str) -> str | None:
    """Return an error message citing GR-GIT-003, or None when the branch name is valid."""
    if name == RELEASE_HEAD or BRANCH.match(name):
        return None
    return (
        "GR-GIT-003 – not '<type>/<issue>-<slug>' (e.g. 'feat/42-formula-versions'; types: "
        f"{', '.join(BRANCH_TYPES)}; issue not padded; slug lowercase kebab-case)"
    )


def commits(rev_range: str) -> list[tuple[str, str]]:
    out = subprocess.run(
        ["git", "log", "--no-merges", "--format=%h%x09%s", rev_range],
        check=True, capture_output=True, text=True,
    ).stdout
    return [tuple(line.split("\t", 1)) for line in out.splitlines() if line]  # type: ignore[misc]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--title", help="pull request title")
    parser.add_argument("--range", dest="rev_range", help="commits to check, e.g. origin/develop..HEAD")
    parser.add_argument("--head-branch", help="pull request branch (GR-GIT-003)")
    args = parser.parse_args(argv)
    if args.title is None and args.rev_range is None and args.head_branch is None:
        parser.error("give --title, --range, --head-branch or several")

    errors: list[str] = []
    warnings: list[str] = []
    if args.title is not None:
        title_errors, title_warnings = check_title(args.title, args.head_branch)
        errors += [f"pull request title {args.title!r}: {msg}" for msg in title_errors]
        warnings += [f"pull request title {args.title!r}: {msg}" for msg in title_warnings]
    if args.head_branch is not None and (msg := check_branch(args.head_branch)):
        errors.append(f"branch {args.head_branch!r}: {msg}")
    if args.rev_range is not None:
        try:
            found = commits(args.rev_range)
        except subprocess.CalledProcessError as exc:
            print(f"check_commits: git log {args.rev_range} failed: {exc.stderr.strip()}", file=sys.stderr)
            return 2
        for sha, subject in found:
            if msg := check_subject(subject):
                errors.append(f"commit {sha} {subject!r}: {msg}")

    for warning in warnings:
        print(f"::warning::{warning}")
    for error in errors:
        print(f"::error::{error}")
    if errors:
        print("Fix: reword the title (its type from the branch, no scope but chore(release) on a release head)"
              " or the commits (git rebase -i, or git commit --amend for the last one);"
              " a wrong branch name needs a new branch (git branch -m, then a new pull request).")
        return 1
    print("Commit messages: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
