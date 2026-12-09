#!/usr/bin/env python3
"""CI scope: which heavy CI work a change can affect (ADR-0061, "CI that skips only what a
change cannot affect").

The path lists below are the only place the skip rules name paths (tested by
scripts/tests/test_ci_scope.py). A path in no list means the full CI. Every skip is decided
inside a job, never by `paths:` under `on:`: the skipped job still reports its check, with a
notice naming the rule, so the merge train (scripts/merge-pr.sh) never waits for a check that
did not start.

Subcommands, each printing `key=value` lines for $GITHUB_OUTPUT:

  paths --profile core --event E [--target B] [--ref R] [--base REV] [--head REV]
      core CI (.github/workflows/ci.yml): `init` and `template` (run | skip), `reason`
      - rule 1: a pull request into develop that changes only DOCS skips Init and Template smoke
        (ADR-0060 adds the root CHANGELOG.md)
      - rule 2: one limited to DOCS and INIT_ONLY runs Init smoke and skips Template smoke
      - rule 4: a push to develop (after the merge train) skips both; the full CI runs on the
        nightly schedule, on release pull requests (into main), on main and on workflow_dispatch
  paths --profile product --event E [--target B] [--ref R] [--base REV] [--head REV]
      managed product workflows (stacks/react/managed/ci.yml, stacks/fastapi/managed/fastapi.yml):
      `web` and `api` (run | skip, the same value), `reason`
      - rule 3: a pull request into develop that changes only PRODUCT_DOCS skips the work of Web and the API jobs
      - rule 4: a push to develop skips it; the full run as in core
  review --action A
      review.yml of core and products, rule 6: `skip` (true | false), `fingerprint`, `reason`. An edit of the
      pull request description (PR_BODY) skips Review record only when the latest completed run
      of Review record on the head (HEAD_SHA in GITHUB_REPOSITORY, read with `gh api`) passed and
      verified the same review lines (the `Review fingerprint` notice it left).

Changed paths of a pull request: `git -c core.quotepath=off diff --name-only --no-renames <merge base> <head>`.
Exit code 0 = decided, 2 = usage or git error. Standard library only (and `gh` for review).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from typing import Callable, Iterable

# --- the path lists (ADR-0061) --------------------------------------------------------------
# A pattern is `dir/**` (everything below dir), `*.ext` (any path ending in .ext) or an exact
# path. Core's generator builds products from stacks/, skills/, policies/, speckit/, agents/,
# design/ and the managed files stacks/*/stack.yaml lists, never from docs/ or specs/.
DOCS = (  # rule 1: no Init smoke, no Template smoke
    "docs/**",
    "specs/**",
    "README.md",
    "CHANGELOG.md",  # ADR-0060 amends rule 1 (release-prep pull request)
)
INIT_ONLY = (  # rule 2: Init smoke, no Template smoke
    "skills/**",
    "policies/**",
    "speckit/**",
    "agents/**",
)
TEMPLATE = (  # always the full CI; listed so the rule is readable (a path in no list is full too)
    "stacks/react/**",
    "stacks/fastapi/**",
    "stacks/common/**",
    "generator/**",
    "design/**",
    ".github/workflows/**",
)
# rule 3 (products): documentation only, except what the application or its mocks may consume
PRODUCT_DOCS = ("docs/**", "*.md")
PRODUCT_NOT_DOCS = ("contracts/**", "docs/data-model.md", "docs/generated/**", "web/**", "api/**", ".factory/**")

DEVELOP = "develop"
FULL_EVENTS = ("schedule", "workflow_dispatch")
REVIEW_CHECK = "Review record"
FINGERPRINT_TITLE = "Review fingerprint"


def matches(path: str, pattern: str) -> bool:
    if pattern.endswith("/**"):
        return path.startswith(pattern[:-2])
    if pattern.startswith("*."):
        return path.endswith(pattern[1:])
    return path == pattern


def in_list(path: str, patterns: Iterable[str]) -> bool:
    return any(matches(path, pattern) for pattern in patterns)


def product_doc(path: str) -> bool:
    return in_list(path, PRODUCT_DOCS) and not in_list(path, PRODUCT_NOT_DOCS)


def decide_core(event: str, target: str, ref: str, paths: list[str]) -> dict[str, str]:
    full = {"init": "run", "template": "run"}
    if event in FULL_EVENTS:
        return {**full, "reason": f"full CI ({event})"}
    if event == "push":
        if ref == f"refs/heads/{DEVELOP}":
            return {"init": "skip", "template": "skip",
                    "reason": "ADR-0061 rule 4: a push to develop after the merge train, whose head was tested "
                              "up to date and green; the full CI runs nightly on develop"}
        return {**full, "reason": f"full CI (push to {ref})"}
    if event != "pull_request":
        return {**full, "reason": f"full CI (event {event})"}
    if target != DEVELOP:
        return {**full, "reason": f"full CI (release pull request into {target})"}
    if not paths:
        return {**full, "reason": "full CI (no changed paths found)"}
    if all(in_list(p, DOCS) for p in paths):
        return {"init": "skip", "template": "skip",
                "reason": "ADR-0061 rule 1: the change touches only docs/, specs/, the root README.md or "
                          "CHANGELOG.md (ADR-0060), "
                          "which the generator never reads"}
    if all(in_list(p, DOCS + INIT_ONLY) for p in paths):
        return {"init": "run", "template": "skip",
                "reason": "ADR-0061 rule 2: the change is limited to skills/, policies/, speckit/ or agents/ "
                          "(and documentation); Init smoke covers it"}
    outside = sorted(p for p in paths if not in_list(p, DOCS + INIT_ONLY))
    return {**full, "reason": f"full CI ({len(outside)} path(s) outside the skip lists, e.g. {outside[0]})"}


def decide_product(event: str, target: str, ref: str, paths: list[str]) -> dict[str, str]:
    """One decision for every managed stack workflow: `web` (react.yml) and `api` (fastapi.yml)."""
    if event == "pull_request" and target == DEVELOP and paths and all(product_doc(p) for p in paths):
        decision, reason = "skip", ("ADR-0061 rule 3: the change touches only documentation (not contracts/, "
                                    "docs/data-model.md, docs/generated/, web/, api/ or .factory/)")
    elif event == "push" and ref == f"refs/heads/{DEVELOP}":
        decision, reason = "skip", ("ADR-0061 rule 4: a push to develop after the merge train, whose head was "
                                    "tested up to date and green; the full run is nightly on develop")
    else:
        decision, reason = "run", f"full CI ({event})"
    return {"web": decision, "api": decision, "reason": reason}


def changed_paths(base: str, head: str) -> list[str]:
    """Changed paths as written, UTF-8 whatever the locale. Standalone on purpose: CI runs this file
    as it is at the merge base, alone, so it keeps its own copy of process_rules.git_paths
    (core.quotepath=off, a quoted name fails closed; #203 E-3, pinned by test_process_rules.py)."""
    def git(*args: str) -> str:
        return subprocess.run(["git", "-c", "core.quotepath=off", *args], check=True, capture_output=True,
                              encoding="utf-8").stdout

    merge_base = git("merge-base", base, head).strip()
    paths = [p for p in git("diff", "--name-only", "--no-renames", merge_base, head).splitlines() if p]
    quoted = [p for p in paths if p.startswith('"')]
    if quoted:
        raise ValueError(f"git printed the quoted path {quoted[0]}: a file name with a control character, "
                         '`"` or `\\` is not supported (core.quotepath=off leaves it quoted)')
    return paths


# --- rule 6: review.yml on an edited description ------------------------------------------
def fingerprint(body: str | None) -> str:
    """Hash of the description lines Review record and Review summary read on the lean path:
    the review line, `Scope:` and `Escalated:` lines and every table row (the findings table).
    A superset is safe: an edit of any of them re-runs the check."""
    kept = [line.strip() for line in (body or "").replace("\r\n", "\n").splitlines()
            if line.strip().startswith(("Review:", "Scope:", "Escalated:", "|"))]
    return hashlib.sha256("\n".join(kept).encode("utf-8")).hexdigest()[:16]


GhApi = Callable[[str], object]


def gh_api(path: str) -> object:
    out = subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def decide_review(action: str, body: str | None, repo: str, head_sha: str, api: GhApi = gh_api) -> dict[str, str]:
    mark = fingerprint(body)
    run = {"skip": "false", "fingerprint": mark}
    if action != "edited":
        return {**run, "reason": f"checked ({action or 'no action'})"}
    try:
        runs = api(f"repos/{repo}/commits/{head_sha}/check-runs?check_name=Review%20record&filter=all&per_page=100")
        done = [r for r in runs.get("check_runs", [])  # type: ignore[union-attr]
                if r.get("name") == REVIEW_CHECK and r.get("status") == "completed"
                and r.get("conclusion") not in ("cancelled", "skipped")]
        if not done:
            return {**run, "reason": "checked (no completed Review record on this head)"}
        last = max(done, key=lambda r: (r.get("completed_at") or "", r.get("id") or 0))
        if last.get("conclusion") != "success":
            return {**run, "reason": f"checked (the last Review record on this head was {last.get('conclusion')})"}
        notes = api(f"repos/{repo}/check-runs/{last['id']}/annotations?per_page=100")
        marks = {n.get("message", "").strip() for n in notes if n.get("title") == FINGERPRINT_TITLE}  # type: ignore[union-attr]
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError, AttributeError, KeyError, TypeError) as exc:
        return {**run, "reason": f"checked (could not read the earlier runs: {type(exc).__name__})"}
    if mark in marks:
        return {"skip": "true", "fingerprint": mark,
                "reason": "ADR-0061 rule 6: the edit leaves the review lines unchanged; the last Review record "
                          "on this head passed with them"}
    return {**run, "reason": "checked (the review lines changed)"}


def emit(values: dict[str, str]) -> None:
    for key, value in values.items():
        print(f"{key}={value}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    paths = sub.add_parser("paths")
    paths.add_argument("--profile", choices=("core", "product"), required=True)
    paths.add_argument("--event", required=True, help="github.event_name")
    paths.add_argument("--target", default="", help="pull request base branch")
    paths.add_argument("--ref", default="", help="github.ref (push)")
    paths.add_argument("--base", default="", help="base revision of a pull request, e.g. origin/develop")
    paths.add_argument("--head", default="HEAD", help="head revision (default HEAD)")
    review = sub.add_parser("review")
    review.add_argument("--action", default="", help="github.event.action")
    args = parser.parse_args(argv)

    if args.command == "review":
        emit(decide_review(args.action, os.environ.get("PR_BODY"), os.environ.get("GITHUB_REPOSITORY", ""),
                           os.environ.get("HEAD_SHA", "")))
        return 0
    changed: list[str] = []
    if args.event == "pull_request":
        if not args.base:
            print("ci_scope: --base is required for pull_request", file=sys.stderr)
            return 2
        try:
            changed = changed_paths(args.base, args.head)
        except subprocess.CalledProcessError as exc:
            print(f"ci_scope: git {' '.join(exc.cmd[1:])} failed: {exc.stderr.strip()}", file=sys.stderr)
            return 2
        except ValueError as exc:
            print(f"ci_scope: {exc}", file=sys.stderr)
            return 2
    if args.profile == "core":
        emit(decide_core(args.event, args.target, args.ref, changed))
    else:
        emit(decide_product(args.event, args.target, args.ref, changed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
