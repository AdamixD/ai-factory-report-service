#!/usr/bin/env python3
"""Issue type check: the type of the branch's issue fits the branch type (core ADR-0040, ADR-0043, ADR-0065, ADR-0072).

The head branch `<type>/<issue>-<slug>` names the issue; GitHub's REST issue resource gives its
type (`type.name`). The check fails when the type is not one the branch type takes
(`process_rules.ALLOWED_TYPES`, the table of the router's gate `issue-type-mismatch`), and when
GitHub answers with an error, does not answer in time or answers something unexpected. An issue
without a type fails when the repository offers issue types (GraphQL `repository.issueTypes`,
ADR-0072) and passes only where it offers none (ADR-0043). The release head `develop` and a name that is not a work
branch are not applicable (`Commit messages` checks the name).

Usage: check_issue_type.py --head-branch NAME [--repo OWNER/NAME] [--warn-unavailable]
  --repo defaults to $GITHUB_REPOSITORY; `gh` reads GH_TOKEN; $ISSUE_TYPE_TIMEOUT (seconds,
  default 20) bounds the call. --warn-unavailable (the pre-push hook, core ADR-0076): when GitHub
  cannot answer, warn and pass – CI checks it again.
Exit code 0 = ok or not applicable, 1 = wrong type or GitHub error, 2 = usage error.
Standard library only.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import process_rules  # noqa: E402

PREFIX = "Issue type:"
DEFAULT_TIMEOUT = 20


def issue_type(repo: str, issue: int, timeout: float) -> str:
    """The issue's type name ('' when it has none). Raises RuntimeError naming a GitHub problem."""
    try:
        done = subprocess.run(["gh", "api", f"repos/{repo}/issues/{issue}", "--jq", '.type.name // ""'],
                              capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise RuntimeError("gh (GitHub CLI) is not installed") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"gh did not answer within {timeout:g} s") from None
    if done.returncode != 0:
        detail = next((line.strip() for line in done.stderr.splitlines() if line.strip()), "")
        raise RuntimeError(f"gh api repos/{repo}/issues/{issue} failed: {detail or f'exit {done.returncode}'}")
    lines = done.stdout.splitlines()
    if len(lines) > 1:
        raise RuntimeError(f"unexpected gh output: {done.stdout.strip()!r}")
    return lines[0].strip() if lines else ""


TYPES_QUERY = ("query($owner:String!,$name:String!){ repository(owner:$owner,name:$name)"
               "{ issueTypes(first:25){ nodes{ name isEnabled } } } }")


def offered_types(repo: str, timeout: float) -> list[str]:
    """The enabled issue types the repository offers ([] when none). Raises RuntimeError naming a GitHub problem."""
    owner, _, name = repo.partition("/")
    try:
        done = subprocess.run(["gh", "api", "graphql", "-f", f"query={TYPES_QUERY}", "-f", f"owner={owner}",
                               "-f", f"name={name}", "--jq",
                               '[.data.repository.issueTypes.nodes[]? | select(.isEnabled) | .name] | join(",")'],
                              capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise RuntimeError("gh (GitHub CLI) is not installed") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"gh did not answer within {timeout:g} s") from None
    if done.returncode != 0:
        detail = next((line.strip() for line in done.stderr.splitlines() if line.strip()), "")
        raise RuntimeError(f"gh api graphql (issue types of {repo}) failed: {detail or f'exit {done.returncode}'}")
    lines = done.stdout.splitlines()
    if len(lines) > 1:
        raise RuntimeError(f"unexpected gh output: {done.stdout.strip()!r}")
    return [t for t in (lines[0].split(",") if lines else []) if t.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--head-branch", required=True, help="pull request branch")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""), help="OWNER/NAME")
    parser.add_argument("--warn-unavailable", action="store_true",
                        help="warn and pass when GitHub cannot answer (the pre-push hook; CI checks again)")
    args = parser.parse_args(argv)

    def unavailable(message: str) -> int:
        if args.warn_unavailable:
            print(f"warning: {PREFIX} {message}; not checked here, CI Issue type checks it")
            return 0
        print(f"::error::{PREFIX} {message}")
        return 1

    parsed = process_rules.parse_branch(args.head_branch)
    if args.head_branch == process_rules.RELEASE_HEAD or parsed is None:
        print(f"{PREFIX} not applicable (branch {args.head_branch!r} is not a work branch)")
        return 0
    if not args.repo:
        parser.error("give --repo OWNER/NAME (or set GITHUB_REPOSITORY)")
    try:
        timeout = float(os.environ.get("ISSUE_TYPE_TIMEOUT") or DEFAULT_TIMEOUT)
    except ValueError:
        parser.error("ISSUE_TYPE_TIMEOUT must be a number of seconds")

    branch_type, issue = parsed
    try:
        found = issue_type(args.repo, issue, timeout)
    except RuntimeError as error:
        return unavailable(f"issue #{issue}: {error}")
    allowed = process_rules.ALLOWED_TYPES.get(branch_type, ())
    if not found:
        try:
            offered = offered_types(args.repo, timeout)
        except RuntimeError as error:
            return unavailable(f"issue #{issue} has no type, and its repository's types could not be read: {error}")
        if not offered:
            print(f"{PREFIX} ok (issue #{issue} has no type, and {args.repo} offers no issue types)")
            return 0
        print(f"::error::{PREFIX} issue #{issue} has no type; a {branch_type}/ branch takes {' or '.join(allowed)}: "
              f"gh issue edit {issue} --type \"{allowed[0]}\" (never a label in its place; "
              f"docs/runbooks/issue-types.md in ai-factory-core)")
        return 1
    if found in allowed:
        print(f"{PREFIX} ok (issue #{issue} is a {found}; a {branch_type}/ branch takes {' or '.join(allowed)})")
        return 0
    print(f"::error::{PREFIX} issue #{issue} has type {found}; a {branch_type}/ branch takes "
          f"{' or '.join(allowed)} (gh issue edit {issue} --type …) (core ADR-0040)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
