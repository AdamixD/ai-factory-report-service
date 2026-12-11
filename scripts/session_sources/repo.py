"""The repository measured: its worktrees from `git worktree list` and the branch's fork point (spec 468)."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime
from pathlib import Path

from .model import Repo, parse_time


class RepoError(Exception):
    pass


def _git(cwd: str, *args: str) -> str:
    try:
        done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    except OSError as error:
        raise RepoError(f"git is not available: {error}") from error
    if done.returncode != 0:
        raise RepoError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def current_branch(cwd: str) -> str:
    branch = _git(cwd, "branch", "--show-current").strip()
    if not branch:
        raise RepoError("HEAD is detached; name the branch with --branch")
    return branch


def worktrees(cwd: str) -> dict[str, str | None]:
    """Every worktree of the repository and the branch checked out in it (None when detached)."""
    found: dict[str, str | None] = {}
    path: str | None = None
    for line in _git(cwd, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):]
            found[path] = None
        elif line.startswith("branch refs/heads/") and path is not None:
            found[path] = line[len("branch refs/heads/"):]
    return found


def fork_time(cwd: str, branch: str, bases: tuple[str, ...]) -> datetime | None:
    """The committer time of the branch's fork point from the first base that exists, or None."""
    for base in bases:
        try:
            point = _git(cwd, "merge-base", base, branch).strip()
            return parse_time(_git(cwd, "show", "-s", "--format=%cI", point).strip())
        except RepoError:
            continue
    return None


def from_git(cwd: str, branch: str, base: str | None = None) -> Repo:
    trees = worktrees(cwd)
    root = next(iter(trees), None) or _git(cwd, "rev-parse", "--show-toplevel").strip()
    bases = (base,) if base else ("origin/develop", "develop")
    return Repo(root=root, worktrees=trees, fork_time=fork_time(cwd, branch, bases))


def from_map(path: Path) -> Repo:
    """A repository described in JSON: {"root", "worktrees": {path: branch}, "fork_time"} (for fixtures)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Repo(root=data["root"], worktrees=dict(data.get("worktrees") or {}),
                    fork_time=parse_time(data.get("fork_time")))
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise RepoError(f"cannot read the repository map {path}: {error}") from error
