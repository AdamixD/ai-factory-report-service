#!/usr/bin/env python3
"""Clean up after merged work: branches and worktrees of ended pull requests (core FR-47, ADR-0076).

The repository setting "Automatically delete head branches" removes the remote branch of a merged
pull request; this command removes the rest:

- a remote branch whose newest pull request is merged or closed (none open) and whose tip is that
  pull request's head – a pull request closed without a merge keeps its branch on GitHub;
- a local branch whose newest pull request is merged or closed (none open) and whose tip is that
  pull request's head or behind it;
- the worktree of such a local branch, when it has no changes and is not this one (it goes first,
  then its branch).

It keeps, and names why: `main`, `develop`, the current branch, a branch with commits that are not
in its pull request, a worktree with changes or a lock, and a local branch whose upstream is gone
but that has no pull request (nothing shows that its work landed).

Usage: clean_merged.py [--remote NAME] [--yes]
Without --yes it only lists; with it, after the maintainer's yes (`af-merge`), it deletes.
Exit code 0 = done (or listed), 1 = a deletion failed (the others still ran), 2 = GitHub or git
could not answer. Standard library only; managed in products.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

PROTECTED = ("main", "develop")
ENDED = ("MERGED", "CLOSED")
GH_TIMEOUT = 60


class Unavailable(Exception):
    pass


@dataclass(frozen=True)
class Pull:
    number: int
    state: str
    head: str
    oid: str


@dataclass(frozen=True)
class Worktree:
    path: str
    branch: str | None
    locked: bool


@dataclass
class Plan:
    delete_remote: list[tuple[str, str]] = field(default_factory=list)  # (branch, why)
    delete_local: list[tuple[str, str]] = field(default_factory=list)
    remove_worktree: list[tuple[str, str]] = field(default_factory=list)  # (path, branch)
    keep: list[tuple[str, str]] = field(default_factory=list)  # (what, why)


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    done = subprocess.run(["git", *args], capture_output=True, text=True)
    if check and done.returncode != 0:
        raise Unavailable(f"git {' '.join(args[:2])} failed: {done.stderr.strip() or f'exit {done.returncode}'}")
    return done


# --- facts ----------------------------------------------------------------------------------

def pulls() -> dict[str, list[Pull]]:
    """Pull requests by head branch, newest first."""
    try:
        done = subprocess.run(["gh", "pr", "list", "--state", "all", "--limit", "1000", "--json",
                               "number,state,headRefName,headRefOid"], capture_output=True, text=True, timeout=GH_TIMEOUT)
    except FileNotFoundError:
        raise Unavailable("gh (GitHub CLI) is not installed") from None
    except subprocess.TimeoutExpired:
        raise Unavailable(f"gh did not answer within {GH_TIMEOUT} s") from None
    if done.returncode != 0:
        raise Unavailable(f"gh pr list failed: {done.stderr.strip() or f'exit {done.returncode}'}")
    try:
        listed = [Pull(int(p["number"]), p["state"], p["headRefName"], p.get("headRefOid") or "")
                  for p in json.loads(done.stdout or "[]")]
    except (ValueError, KeyError, TypeError) as error:
        raise Unavailable(f"unexpected gh output: {error}") from None
    by_head: dict[str, list[Pull]] = {}
    for pull in sorted(listed, key=lambda p: -p.number):
        by_head.setdefault(pull.head, []).append(pull)
    return by_head


def local_branches() -> dict[str, tuple[str, bool]]:
    """Local branch -> (tip, upstream gone)."""
    out = git("for-each-ref", "--format=%(refname:short)%00%(objectname)%00%(upstream:track)", "refs/heads").stdout
    found: dict[str, tuple[str, bool]] = {}
    for line in out.splitlines():
        name, sha, track = (line.split("\0") + ["", ""])[:3]
        found[name] = (sha, track.strip() == "[gone]")
    return found


def remote_branches(remote: str) -> dict[str, str]:
    out = git("ls-remote", "--heads", remote).stdout
    return {ref.removeprefix("refs/heads/"): sha for sha, ref in (line.split("\t") for line in out.splitlines() if line)}


def worktrees() -> list[Worktree]:
    found: list[Worktree] = []
    path, branch, locked = None, None, False
    for line in git("worktree", "list", "--porcelain").stdout.splitlines() + [""]:
        if line.startswith("worktree "):
            path, branch, locked = line.removeprefix("worktree "), None, False
        elif line.startswith("branch "):
            branch = line.removeprefix("branch refs/heads/")
        elif line.startswith("locked"):
            locked = True
        elif not line and path:
            found.append(Worktree(path, branch, locked))
            path = None
    return found


def contains(newer: str, older: str) -> bool:
    """Whether commit `older` is `newer` or an ancestor of it (False when an object is missing)."""
    return older == newer or git("merge-base", "--is-ancestor", older, newer, check=False).returncode == 0


# --- plan -----------------------------------------------------------------------------------

def ended_pull(heads: dict[str, list[Pull]], branch: str) -> tuple[Pull | None, str]:
    """(the newest pull request when every one of the branch is merged or closed, why not)."""
    found = heads.get(branch, [])
    if not found:
        return None, "no pull request"
    if any(p.state == "OPEN" for p in found):
        return None, f"#{next(p for p in found if p.state == 'OPEN').number} is open"
    return found[0], ""


def plan(heads: dict[str, list[Pull]], local: dict[str, tuple[str, bool]], remote: dict[str, str],
         trees: list[Worktree], current_tree: str, current_branch: str | None, remote_name: str) -> Plan:
    result = Plan()
    for branch, sha in sorted(remote.items()):
        if branch in PROTECTED:
            continue
        pull, _ = ended_pull(heads, branch)
        if pull is None:
            continue
        if sha != pull.oid:
            result.keep.append((f"{remote_name}/{branch}", f"#{pull.number} {pull.state.lower()}: its tip is not the "
                                                            "pull request's head"))
            continue
        result.delete_remote.append((branch, f"#{pull.number} {pull.state.lower()}"))
    for branch, (sha, gone) in sorted(local.items()):
        if branch in PROTECTED:
            continue
        pull, why = ended_pull(heads, branch)
        if pull is None:
            if gone and why == "no pull request":
                result.keep.append((branch, "upstream gone, no pull request: nothing shows its work landed"))
            continue
        label = f"#{pull.number} {pull.state.lower()}"
        if branch == current_branch:
            result.keep.append((branch, f"{label}: the current branch"))
            continue
        if not pull.oid or not contains(pull.oid, sha):
            result.keep.append((branch, f"{label}: local commits not in #{pull.number}"))
            continue
        tree = next((t for t in trees if t.branch == branch), None)
        if tree is not None:
            if Path(tree.path).resolve() == Path(current_tree).resolve():
                result.keep.append((branch, f"{label}: checked out here"))
                continue
            if tree.locked:
                result.keep.append((tree.path, f"{label}: the worktree is locked"))
                continue
            changes = git("-C", tree.path, "status", "--porcelain", check=False)
            if changes.returncode != 0 or changes.stdout.strip():
                result.keep.append((tree.path, f"{label}: the worktree has changes"))
                continue
            result.remove_worktree.append((tree.path, branch))
        result.delete_local.append((branch, label))
    return result


def show(result: Plan, remote_name: str) -> None:
    for branch, why in result.delete_remote:
        print(f"delete remote branch  {remote_name}/{branch}  ({why})")
    for path, branch in result.remove_worktree:
        print(f"remove worktree       {path}  ({branch})")
    for branch, why in result.delete_local:
        print(f"delete local branch   {branch}  ({why})")
    for what, why in result.keep:
        print(f"keep                  {what}  ({why})")
    if not (result.delete_remote or result.delete_local or result.remove_worktree):
        print("nothing to delete")


def execute(result: Plan, remote_name: str) -> int:
    failed = 0
    steps = ([("worktree", "remove", path) for path, _ in result.remove_worktree]
             + [("branch", "-D", branch) for branch, _ in result.delete_local]
             + [("push", remote_name, "--delete", branch) for branch, _ in result.delete_remote])
    for step in steps:
        done = git(*step, check=False)
        if done.returncode == 0:
            print(f"done: git {' '.join(step)}")
        else:
            failed += 1
            print(f"failed: git {' '.join(step)}: {done.stderr.strip()}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--remote", default="origin", help="the remote (default origin)")
    parser.add_argument("--yes", action="store_true", help="delete; only after the maintainer's yes")
    args = parser.parse_args(argv)
    try:
        git("fetch", "--quiet", "--prune", args.remote)
        heads = pulls()
        result = plan(heads, local_branches(), remote_branches(args.remote), worktrees(),
                      git("rev-parse", "--show-toplevel").stdout.strip(),
                      git("branch", "--show-current").stdout.strip() or None, args.remote)
    except Unavailable as error:
        print(f"clean-up: {error}; nothing deleted")
        return 2
    show(result, args.remote)
    if not args.yes:
        if result.delete_remote or result.delete_local or result.remove_worktree:
            print("dry run: nothing deleted; run again with --yes after the maintainer's yes")
        return 0
    return execute(result, args.remote)


if __name__ == "__main__":
    sys.exit(main())
