#!/usr/bin/env python3
"""Withdrawn work: the one rule that the router, the merge train and `withdraw.py` share (core FR-51, ADR-0082).

Work on issue N is **withdrawn** when any of these signals holds:
- `not-planned`: N is closed as not planned;
- `dropped`: N's roadmap row is `dropped` on the integration branch (`origin/develop`), never the
  work branch's own copy, which a parallel session has not updated;
- `record`: a comment on N carries the withdrawal marker `<!-- af-withdrawn -->` (so a reopened
  issue stays withdrawn; a quoted or hand-written "Withdrawn by" line without the marker does not
  count);
- the same three for the intake issue named by the first line of N's body, `From #M` or
  `From <owner>/<repo>#M` (core FR-55), with the kind prefixed `intake-` (one level only).

The record a withdrawal writes is a comment whose first line is
`Withdrawn by @<login> (on behalf of <name>): <reason>`, followed by the marker; a roadmap row's
Notes carry the same line without the marker.

Usage: withdrawal_rules.py check --issue N [--repo OWNER/NAME] [--roadmap-ref REF]
  Exit 0 = not withdrawn, 1 = withdrawn (one line names the signal), 2 = cannot read (gh, git).
  The roadmap comes from `git show REF:docs/roadmap.md` (default origin/develop); a missing ref or
  file gives no row signal.
Standard library only; products receive this file as a managed copy (core ADR-0065).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_roadmap as roadmap_rules  # noqa: E402
import process_rules  # noqa: E402

MARKER = "<!-- af-withdrawn -->"
ROADMAP = "docs/roadmap.md"
DEFAULT_REF = f"origin/{process_rules.INTEGRATION}"
GH_TIMEOUT = process_rules.GH_TIMEOUT
VIEW_FIELDS = "number,state,stateReason,body,comments"
# The pull requests of issue N: GitHub's closing keywords and `Refs #N` (partial work, af-pr).
REFERENCE = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?|refs?)\s*:?\s+#([1-9]\d*)\b", re.IGNORECASE)
FROM_LINE = re.compile(r"^From (?:([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+))?#([1-9]\d*)\s*$")
RECORD_SEARCH = '"Withdrawn by" in:comments'

View = Callable[[int, "str | None"], dict]


@dataclass(frozen=True)
class Signal:
    kind: str  # not-planned | dropped | record, or intake-<kind>
    issue: int
    repo: str | None = None
    detail: str = ""

    def describe(self) -> str:
        ref = f"{self.repo}#{self.issue}" if self.repo else f"#{self.issue}"
        base = self.kind.removeprefix("intake-")
        text = {"not-planned": f"{ref} is closed as not planned",
                "dropped": f"the roadmap row {self.detail} of {ref} is dropped on {process_rules.INTEGRATION}",
                "record": f"{ref} carries the withdrawal record ({self.detail})"}[base]
        return f"its intake issue: {text}" if self.kind.startswith("intake-") else text


# --- the record ----------------------------------------------------------------


def notes(login: str, reason: str, behalf: str | None = None) -> str:
    """The record's line: `Withdrawn by @<login> (on behalf of <name>): <reason>` (a row's Notes)."""
    who = f"@{login.lstrip('@')}" + (f" (on behalf of {behalf.strip()})" if behalf and behalf.strip() else "")
    return f"Withdrawn by {who}: {' '.join(reason.split())}"


def record(login: str, reason: str, behalf: str | None = None) -> str:
    """The comment on an issue or pull request: the line, then the marker the rule reads."""
    return f"{notes(login, reason, behalf)}\n\n{MARKER}\n"


def record_line(comments: Iterable[dict] | None) -> str | None:
    """The first line of the last comment that carries the marker, or None."""
    found = None
    for comment in comments or []:
        body = (comment or {}).get("body") or ""
        if MARKER in body:
            found = next((line.strip() for line in body.splitlines() if line.strip() and line.strip() != MARKER), MARKER)
    return found


# --- facts of an issue -----------------------------------------------------------


def not_planned(data: dict) -> bool:
    state = str(data.get("state") or "").upper()
    reason = str(data.get("stateReason") or "").upper().replace(" ", "_")
    return state == "CLOSED" and reason == "NOT_PLANNED"


def intake_of(body: str | None) -> tuple[str | None, int] | None:
    """`From #M` (or `From <owner>/<repo>#M`) on the first line of a body → (repo or None, M)."""
    first = next((line.strip() for line in (body or "").splitlines() if line.strip()), "")
    match = FROM_LINE.match(first)
    return (match.group(1), int(match.group(2))) if match else None


def references(body: str | None) -> set[int]:
    return {int(number) for number in REFERENCE.findall(body or "")}


def pulls_of(issue: int, pulls: Iterable[dict]) -> list[dict]:
    """The pull requests of the work on `issue`: head `<type>/N-…` or `Closes/Fixes/Resolves/Refs #N`."""
    found = []
    for pull in pulls:
        parsed = process_rules.parse_branch(pull.get("headRefName"))
        if (parsed and parsed[1] == issue) or issue in references(pull.get("body")):
            found.append(pull)
    return found


def roadmap_items(text: str | None) -> list:
    if not text:
        return []
    items, _ = roadmap_rules.parse_items(roadmap_rules.sections(text.splitlines()))
    return items


def dropped_rows(issue: int, roadmap_text: str | None) -> list[str]:
    return [item.id for item in roadmap_items(roadmap_text) if item.issue == issue and item.state == "dropped"]


def own_signals(data: dict, roadmap_text: str | None = None, repo: str | None = None, prefix: str = "") -> list[Signal]:
    number = int(data.get("number") or 0)
    found: list[Signal] = []
    if not_planned(data):
        found.append(Signal(f"{prefix}not-planned", number, repo))
    for row in dropped_rows(number, roadmap_text) if roadmap_text else []:
        found.append(Signal(f"{prefix}dropped", number, repo, row))
    line = record_line(data.get("comments"))
    if line:
        found.append(Signal(f"{prefix}record", number, repo, line))
    return found


def signals(data: dict, view: View, roadmap_text: str | None = None) -> list[Signal]:
    """Every signal of the issue in `data` (a `gh issue view --json VIEW_FIELDS` answer) and of its
    intake issue, read with `view(number, repo)`; `view` raises RuntimeError when it cannot read."""
    found = own_signals(data, roadmap_text)
    intake = intake_of(data.get("body"))
    if intake:
        repo, number = intake
        found += own_signals(view(number, repo), None, repo, "intake-")
    return found


# --- gh ----------------------------------------------------------------------------


def gh_run(args: list[str], timeout: float = GH_TIMEOUT) -> str:
    """Standard output of `gh <args>`; RuntimeError names a missing gh, a timeout or a failure."""
    try:
        done = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise RuntimeError("gh (GitHub CLI) is not installed") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"gh did not answer within {timeout:g} s") from None
    if done.returncode != 0:
        detail = next((line.strip() for line in done.stderr.splitlines() if line.strip()), "")
        raise RuntimeError(f"gh {' '.join(args[:3])}: {detail or f'exit {done.returncode}'}")
    return done.stdout


def gh_json(args: list[str], timeout: float = GH_TIMEOUT):
    stdout = gh_run(args, timeout)
    try:
        return json.loads(stdout or "null")
    except json.JSONDecodeError as error:
        raise RuntimeError(f"unexpected gh output: {error}") from None


def gh_view(default_repo: str | None = None, timeout: float = GH_TIMEOUT) -> View:
    def view(number: int, repo: str | None = None) -> dict:
        args = ["issue", "view", str(number), "--json", VIEW_FIELDS]
        target = repo or default_repo
        if target:
            args += ["--repo", target]
        data = gh_json(args, timeout)
        if not isinstance(data, dict):
            raise RuntimeError(f"unexpected gh output for issue #{number}")
        return data
    return view


def reopened(repo: str | None = None, timeout: float = GH_TIMEOUT) -> list[dict]:
    """Open issues carrying the withdrawal marker: one search (a coarse filter), then the marker decides."""
    args = ["issue", "list", "--state", "open", "--search", RECORD_SEARCH, "--json", "number,title,comments",
            "--limit", "50"]
    if repo:
        args += ["--repo", repo]
    listed = gh_json(args, timeout) or []
    if not isinstance(listed, list):
        raise RuntimeError("unexpected gh output for the open issues")
    return sorted(({"number": int(i["number"]), "title": i.get("title") or ""} for i in listed
                   if isinstance(i, dict) and record_line(i.get("comments"))), key=lambda i: i["number"])


def roadmap_at(ref: str, cwd: str | Path | None = None) -> str | None:
    """`docs/roadmap.md` at `ref`, or None when the ref or the file is missing."""
    done = subprocess.run(["git", "show", f"{ref}:{ROADMAP}"], cwd=cwd, capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else None


def check(issue: int, repo: str | None = None, ref: str = DEFAULT_REF) -> list[Signal]:
    view = gh_view(repo)
    return signals(view(issue, None), view, roadmap_at(ref))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="withdrawn work (core FR-51, ADR-0082)")
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("check", help="is the work on an issue withdrawn?")
    one.add_argument("--issue", type=int, required=True)
    one.add_argument("--repo", default=None, help="OWNER/NAME (default: the current repository)")
    one.add_argument("--roadmap-ref", default=DEFAULT_REF, help=f"where the roadmap is read (default {DEFAULT_REF})")
    args = parser.parse_args(argv)
    try:
        found = check(args.issue, args.repo, args.roadmap_ref)
    except RuntimeError as error:
        print(f"withdrawal_rules: {error}", file=sys.stderr)
        return 2
    if not found:
        return 0
    more = f" (and {len(found) - 1} more signal(s))" if len(found) > 1 else ""
    print(f"#{args.issue} is withdrawn: {found[0].describe()}{more}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
