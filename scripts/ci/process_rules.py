#!/usr/bin/env python3
"""Process rules: the one definition the checks and the router import (core ADR-0065, spec 203 FR-001).

- the integration and production branches and the head of the release pull request;
- the branch types and the branch name `<type>/<issue>-<slug>` (GR-GIT-003): the issue not
  padded, slug segments lowercase kebab-case words or a version that keeps its dots
  (`chore/204-release-v0.2.0`);
- the base each type is made from (`hotfix` from `main`, every other type from `develop`);
- the sync branch `sync/<issue>-core-vX.Y.Z` (core ADR-0064);
- the issue types a branch type takes (core ADR-0040, ADR-0043; an issue without a type passes);
- the title types a pull request's head allows and the one scope `chore(release)`, only and
  always on a release head (GR-GIT-001, spec 380): `title_problems`;
- the new spec directories of a branch (NFR-10, ADR-0019);
- when the process checks (`Spec artefacts`, `Review record`, the review comment) skip a pull
  request: a target other than `develop`, or a sync pull request from core that
  `sync_exemption.py` finds exempt (ADR-0064);
- how a script reads paths from git (#203 E-3, spec 352): `git_paths` and `git_status_paths` run
  `git -c core.quotepath=off`, decode UTF-8 whatever the locale, and raise `QuotedPath` for a name
  git still quotes (a control character, `"` or `\\`), so no check decides on an escaped name.

Copies stay outside this module, each pinned to it by scripts/tests/test_process_rules.py:
`check_catalogue_changes.py` and `sync_exemption.py` (product CI runs them as they are at the
merge base; they pass `-c core.quotePath=false` inline), the path reader of `ci_scope.py` (CI runs
it alone from the merge base) and the type list of `create-feature-branch.sh` (bash).

`develop_pull_request` (and its command line, below) is the one answer to "a pull request of
issue N into develop is merged (or open)": the merge train's `--hotfix` and the router use it
(core ADR-0065).

Standard library only. Importing it only sets `sys.dont_write_bytecode`, puts this directory on
`sys.path` and imports `sync_exemption` when present; it reads nothing and calls no program.
Products receive it as a managed copy next to the checks in scripts/ci/.

Usage: process_rules.py develop-pr --issue N [--state merged|open] [--repo OWNER/NAME]
  stdout: `<number>\t<head branch>` of the first such pull request
Exit code 0 = found, 1 = none, 2 = usage error or a gh problem (named on stderr).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable

sys.dont_write_bytecode = True  # never leave __pycache__ in a product's scripts/ci

INTEGRATION = "develop"
PRODUCTION = "main"
RELEASE_HEAD = INTEGRATION  # head of the release pull request into main (ADR-0002)
BRANCH_TYPES = ("feat", "fix", "chore", "docs", "refactor", "spike", "hotfix", "sync")
CREATED_TYPES = tuple(t for t in BRANCH_TYPES if t != "sync")  # create-feature-branch.sh; sync comes from product sync
SEGMENT = r"(?:[a-z0-9]+|v?[0-9]+(?:\.[0-9]+)+)"  # a kebab-case word, or a version that keeps its dots
BRANCH = re.compile(rf"^({'|'.join(BRANCH_TYPES)})/([1-9][0-9]*)-({SEGMENT}(?:-{SEGMENT})*)$")  # type, issue, slug
SYNC_BRANCH = re.compile(r"^sync/([1-9][0-9]*)-core-v(\d+\.\d+\.\d+)$")  # issue, version (ADR-0064)
# Issue types a branch type takes (core ADR-0040, ADR-0043); an issue without a type passes.
ALLOWED_TYPES = {
    "feat": ("User Story", "Task"),
    "fix": ("Bug",),
    "hotfix": ("Bug",),
    "chore": ("Task",),
    "docs": ("Task",),
    "refactor": ("Task",),
    "spike": ("Task",),
    "sync": ("Task",),
}
# Title types a pull request's head allows (GR-GIT-001, spec 380): the branch type, `fix` for a
# Task on `feat/` that fixes defects, `ci`/`test`/`build` on `fix/` and `chore/`; `develop` is
# the head of the release pull request into main.
TITLE_TYPES = {
    "feat": ("feat", "fix"),
    "fix": ("fix", "ci", "test", "build"),
    "chore": ("chore", "ci", "test", "build"),
    "docs": ("docs",),
    "refactor": ("refactor",),
    "hotfix": ("fix",),
    "sync": ("chore",),
    "spike": ("chore",),
    RELEASE_HEAD: ("chore",),
}
# The one scope (`chore(release)`): on the release-prep branch `scripts/release.py prepare`
# creates and on the release pull request, which both require it (ADR-0060).
RELEASE_SCOPE = "release"
RELEASE_BRANCH = re.compile(r"^chore/([1-9][0-9]*)-release-v\d+\.\d+\.\d+$")
SYNC_REASON = "sync pull request from core, ADR-0064"

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import sync_exemption  # noqa: E402
except ImportError:  # no helper next to this copy (the merge base has none, ADR-0064): nothing is exempt
    sync_exemption = None


def parse_branch(name: str | None) -> tuple[str, int] | None:
    """(type, issue) of a work branch name, or None."""
    match = BRANCH.match(name or "")
    return (match.group(1), int(match.group(2))) if match else None


def branch_base(branch_type: str) -> str:
    """The branch a work branch of this type is made from."""
    return PRODUCTION if branch_type == "hotfix" else INTEGRATION


def is_release_head(name: str | None) -> bool:
    """True for a release-prep branch `chore/<N>-release-vX.Y.Z` and for `develop`."""
    return name == RELEASE_HEAD or bool(RELEASE_BRANCH.match(name or ""))


def title_problems(title_type: str, scope: str | None, head: str | None) -> list[str]:
    """What a pull request title of `title_type` and `scope` breaks on `head` (GR-GIT-001).

    `head` None (a local run without the branch) checks only that a scope is `chore(release)`;
    a head that is not a valid branch name gets no pairing problem (GR-GIT-003 names it)."""
    problems: list[str] = []
    release = f"chore({RELEASE_SCOPE})"
    if scope is not None and (scope != RELEASE_SCOPE or title_type != "chore"):
        problems.append(f"the only scope is '{release}', on a release head; put the area in the description")
    if head is None:
        return problems
    key = head if head == RELEASE_HEAD else (parse_branch(head) or (None,))[0]
    if key is None:
        return problems
    allowed = TITLE_TYPES[key]
    if title_type not in allowed:
        where = "head develop" if key == RELEASE_HEAD else f"a {key}/ branch"
        problems.append(f"type '{title_type}' does not fit {where}: use {', '.join(allowed)}")
    if is_release_head(head) and scope != RELEASE_SCOPE and not problems:
        problems.append(f"a release head ({head}) is titled '{release}: #<issue> vX.Y.Z'")
    elif scope == RELEASE_SCOPE and not is_release_head(head):
        problems.append(f"'{release}' only on chore/<N>-release-vX.Y.Z or head develop, not {head}")
    return problems


class QuotedPath(ValueError):
    """Git printed a path in quotes although core.quotepath is off."""


def git_text(*args: str, cwd: str | Path | None = None) -> str:
    """stdout of `git -c core.quotepath=off <args>`, decoded as UTF-8 whatever the locale.

    Raises subprocess.CalledProcessError when git fails."""
    return subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=cwd, check=True,
                          capture_output=True, encoding="utf-8").stdout


def plain_path(path: str) -> str:
    """The path as git printed it; QuotedPath when git quoted it (it then starts with `"`)."""
    if path.startswith('"'):
        raise QuotedPath(f"git printed the quoted path {path}: a file name with a control character, "
                         '`"` or `\\` is not supported (core.quotepath=off leaves it quoted)')
    return path


def git_paths(*args: str, cwd: str | Path | None = None) -> list[str]:
    """The paths of a git command that prints one per line (`diff --name-only`, `ls-files`,
    `ls-tree --name-only`, `diff-tree --name-only`): non-empty lines, each through plain_path."""
    return [plain_path(line) for line in git_text(*args, cwd=cwd).splitlines() if line]


def git_status_paths(*args: str, cwd: str | Path | None = None) -> list[tuple[str, str]]:
    """(status, path) of each line of a `--name-status --no-renames` command, the path through plain_path."""
    pairs = []
    for line in git_text(*args, cwd=cwd).splitlines():
        if line:
            status, _, path = line.partition("\t")
            pairs.append((status, plain_path(path)))
    return pairs


def existing_spec_dirs(rev: str) -> set[str]:
    """Spec directories `specs/<name>` on a revision (the merge base): immutable for the branch."""
    return set(git_paths("ls-tree", "-d", "--name-only", rev, "specs/"))


def new_spec_dirs(changed: Iterable[str], existing: set[str]) -> set[str]:
    """`specs/<name>` directories of changed paths `specs/<name>/<file…>` that are not in `existing`."""
    found = {"/".join(path.split("/")[:2]) for path in changed if path.startswith("specs/") and path.count("/") >= 2}
    return found - existing


def skip_reason(base: str, head: str, target: str | None, head_branch: str) -> str | None:
    """Why a process check skips the pull request, or None when it checks it.

    May raise subprocess.CalledProcessError (the sync exemption reads git)."""
    if target != INTEGRATION:
        return f"target {target}"
    if sync_exemption and sync_exemption.exemption(base, head, head_branch)[0]:
        return SYNC_REASON
    return None


GH_TIMEOUT = 20


def develop_pull_request(issue: int, state: str = "merged", repo: str | None = None,
                         timeout: float = GH_TIMEOUT) -> tuple[int, str] | None:
    """(number, head) of the first pull request into develop, in `state`, whose head is a work branch
    of `issue` (any type and slug: normally fix/<N>-<slug> of a hotfix, ADR-0065), or None.

    Raises RuntimeError naming the problem when gh is missing, fails, times out or answers
    something unexpected."""
    args = ["gh", "pr", "list", "--base", INTEGRATION, "--state", state, "--json", "number,headRefName", "--limit", "200"]
    if repo:
        args += ["--repo", repo]
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise RuntimeError("gh (GitHub CLI) is not installed") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"gh did not answer within {timeout:g} s") from None
    if done.returncode != 0:
        detail = next((line.strip() for line in done.stderr.splitlines() if line.strip()), "")
        raise RuntimeError(f"gh pr list --base {INTEGRATION} --state {state} failed: {detail or f'exit {done.returncode}'}")
    try:
        listed = json.loads(done.stdout or "[]")
        for pr in listed:
            parsed = parse_branch(pr.get("headRefName"))
            if parsed and parsed[1] == issue:
                return int(pr["number"]), pr["headRefName"]
    except (json.JSONDecodeError, AttributeError, KeyError, TypeError, ValueError) as error:
        raise RuntimeError(f"unexpected gh output: {error}") from None
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="process rules: a pull request of an issue into develop")
    sub = parser.add_subparsers(dest="command", required=True)
    develop = sub.add_parser("develop-pr", help="the first pull request into develop of an issue")
    develop.add_argument("--issue", type=int, required=True)
    develop.add_argument("--state", choices=("merged", "open"), default="merged")
    develop.add_argument("--repo", default=None, help="OWNER/NAME (default: the current repository)")
    args = parser.parse_args(argv)
    try:
        found = develop_pull_request(args.issue, args.state, args.repo)
    except RuntimeError as error:
        print(f"process_rules: {error}", file=sys.stderr)
        return 2
    if found is None:
        return 1
    print(f"{found[0]}\t{found[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
