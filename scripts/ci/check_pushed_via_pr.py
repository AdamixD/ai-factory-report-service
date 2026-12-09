#!/usr/bin/env python3
"""Changes reach develop and main only through a merged pull request (CI `Through a pull request`, GR-GIT-004).

Runs on a push to `develop` or `main`. Every commit on the first-parent chain from the
previous tip (`--before`) to the pushed tip (`--after`) must be the merge result of a pull
request merged into that branch: its `merge_commit_sha` (a squash commit into `develop`, the
merge commit of a release into `main`, ADR-0002). The pull requests come from the GitHub REST
API (`gh api`, recently updated closed pull requests into the branch); one retry covers a
merge the API does not list yet.

Fails on a commit pushed without a pull request and on a push that rewrites the branch (the
previous tip is not an ancestor). Passes the first push of a repository, which creates the
branches (`--before` is all zeros; the exception of GR-GIT-004, core ADR-0042).

Usage: check_pushed_via_pr.py --repo OWNER/NAME --branch NAME --before SHA --after SHA
Exit code 0 = ok, 1 = a commit did not come through a pull request, 2 = usage, git or API error.
Standard library only; products run it with plain python3 (`gh` is on GitHub-hosted runners).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

RULE = "GR-GIT-004"
BRANCHES = ("develop", "main")
PAGES = 3  # 300 most recently updated closed pull requests into the branch
RETRY_DELAY = float(os.environ.get("CHECK_PUSHED_VIA_PR_RETRY_DELAY", "15"))


class Failure(Exception):
    pass


def git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout
    except subprocess.CalledProcessError as exc:
        raise Failure(f"git {' '.join(args)} failed: {exc.stderr.strip()}") from exc


def merged_shas(repo: str, branch: str) -> set[str]:
    """`merge_commit_sha` of the merged pull requests into `branch` most recently updated."""
    shas: set[str] = set()
    for page in range(1, PAGES + 1):
        path = f"repos/{repo}/pulls?state=closed&base={branch}&sort=updated&direction=desc&per_page=100&page={page}"
        try:
            out = subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True).stdout
            pulls = json.loads(out)
        except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
            detail = exc.stderr.strip() if isinstance(exc, subprocess.CalledProcessError) else str(exc)
            raise Failure(f"gh api {path} failed: {detail}") from exc
        shas |= {p["merge_commit_sha"] for p in pulls if p.get("merged_at") and p.get("merge_commit_sha")}
        if len(pulls) < 100:
            break
    return shas


def check(repo: str, branch: str, before: str, after: str) -> list[str]:
    pushed = git("rev-list", "--first-parent", f"{before}..{after}").split()
    if not pushed:
        return []
    shas = merged_shas(repo, branch)
    missing = [sha for sha in pushed if sha not in shas]
    if missing:
        time.sleep(RETRY_DELAY)
        shas = merged_shas(repo, branch)
        missing = [sha for sha in pushed if sha not in shas]
    return [
        f"{RULE} – commit {sha[:7]} {git('log', '-1', '--format=%s', sha).strip()!r} reached {branch} "
        "without a merged pull request (use a work branch and the merge train, scripts/merge-pr.sh)"
        for sha in missing
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True, help="OWNER/NAME")
    parser.add_argument("--branch", required=True, help="the pushed branch")
    parser.add_argument("--before", required=True, help="the branch tip before the push")
    parser.add_argument("--after", required=True, help="the pushed tip")
    args = parser.parse_args(argv)

    if args.branch not in BRANCHES:
        print(f"{RULE}: {args.branch} is not develop or main; nothing to check")
        return 0
    if not args.before.strip("0"):
        print(f"::notice::{RULE}: the first push creates {args.branch} (the exception of the rule, core ADR-0042)")
        return 0
    try:
        ancestor = subprocess.run(["git", "merge-base", "--is-ancestor", args.before, args.after]).returncode
        if ancestor == 1:
            print(f"::error::{RULE} – the push rewrote {args.branch}: {args.before[:7]} is not an ancestor of {args.after[:7]}")
            return 1
        if ancestor != 0:
            raise Failure(f"git merge-base --is-ancestor {args.before} {args.after} failed (fetch-depth: 0?)")
        errors = check(args.repo, args.branch, args.before, args.after)
    except Failure as exc:
        print(f"::error::{RULE}: {exc}", file=sys.stderr)
        return 2
    for error in errors:
        print(f"::error::{error}")
    if errors:
        return 1
    print(f"{RULE}: every commit pushed to {args.branch} came from a merged pull request")
    return 0


if __name__ == "__main__":
    sys.exit(main())
