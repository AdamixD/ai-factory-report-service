#!/usr/bin/env python3
"""Execution record of a branch (FR-38, FR-64, ADR-0096, ADR-0095, ADR-0107; spec 238, spec 525).

`af-pr` runs it after its review gate. It measures the branch through the session sources
(`scripts/session_sources/`, ADR-0095), adds the step timeline of version 2 – the Spec Kit steps and review:
the earliest invocation the sessions show, else specify's feature hook, the branch's commits (a step starts
at the commit before the one that ends it) or review's round 1 (spec 525 data-model.md) – and

- `write`: writes the record `specs/<feature>/usage.json` of the one spec directory the branch adds
  (spec 238 data-model.md, spec 525 contracts/execution-record-v2.md), prints its `Usage:` line, and names on
  stderr every Spec Kit step the record does not show as invoked and `review.md` does not override (CI
  `Review record` fails them, FR-64), then the unverified and the overridden steps;
- `line`: prints the `Usage:` line only (the lean path, spec 238 contracts/usage-line.md);
- `check FILE`: says whether FILE is a record of this schema and of a known version (1 or 2).

The record holds counts, model and step names, timestamps, statuses, the reasons of gaps, the spec
directory's name, the branch and base names and the head SHA – no session content, session id or path.
Nothing measured is not an error: the tools are then `none` or `unavailable` and the commits give the steps.

Usage: execution_record.py write|line [--base REV] [--repo DIR] [--claude-home DIR] [--copilot-home DIR]
                                       [--now ISO] [--away-minutes N]
       execution_record.py check FILE
Exit 0 = done; 1 = `check` found a problem; 2 = refused (develop, main, a detached head, not exactly one
new spec directory for `write`), a usage or a git error. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "ci"))
import process_rules  # noqa: E402
import record_rules  # noqa: E402  (the record's own rules, shared with CI Review record; ADR-0107)
from session_sources import AWAY, adapters, measure  # noqa: E402
from session_sources.model import parse_time  # noqa: E402
from session_sources.repo import RepoError, from_git  # noqa: E402

PREFIX = "execution_record:"
SCHEMA = record_rules.SCHEMA
VERSION = record_rules.VERSION
SUMMARY_VERSIONS = (1,)  # the branch summary versions this record knows (spec 468 data-model.md)
RECORD = "usage.json"
STEPS = record_rules.STEPS_V2
STEP_FILES = {"specify": "spec.md", "plan": "plan.md", "tasks": "tasks.md"}
COMMITS = "commits"
HOOK = "hook"  # specify started by its feature hook, not invoked itself (ADR-0107)
HOOK_STEP = "ai-factory-feature"  # the step name the session sources give the feature hook
REVIEW = "review"
REVIEW_SKILL = "af-code-review"
RECORD_REVIEW = "review.md"  # the review step started from round 1 of the review record
BASES = ("origin/develop", "develop")
PROTECTED = (process_rules.INTEGRATION, process_rules.PRODUCTION)


class Refused(Exception):
    """The record cannot be made here; the message says why (exit 2)."""


# --- git ---------------------------------------------------------------------


def resolves(root: str | Path, rev: str) -> bool:
    return subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"], cwd=root,
                          capture_output=True).returncode == 0


def toplevel(directory: str) -> Path:
    try:
        return Path(process_rules.git_text("rev-parse", "--show-toplevel", cwd=directory).strip())
    except (subprocess.CalledProcessError, OSError) as error:
        raise Refused(f"{directory} is not in a git repository") from error


def work_branch(root: Path) -> str:
    branch = process_rules.git_text("branch", "--show-current", cwd=root).strip()
    if not branch:
        raise Refused("HEAD is detached; check out the work branch")
    if branch in PROTECTED:
        raise Refused(f"on {branch}: the execution record belongs to a work branch")
    return branch


def pick_base(root: Path, base: str | None) -> str:
    for candidate in (base,) if base else BASES:
        if resolves(root, candidate):
            return candidate
    raise Refused(f"base {base} not found" if base else f"none of {', '.join(BASES)} exists; pass --base")


def feature_dir(root: Path, base: str) -> str:
    """The one spec directory `specs/<name>` the branch adds (the rule of CI `Spec artefacts`)."""
    merge_base = process_rules.git_text("merge-base", base, "HEAD", cwd=root).strip()
    changed = process_rules.git_paths("diff", "--name-only", "--no-renames", merge_base, "HEAD", cwd=root)
    existing = set(process_rules.git_paths("ls-tree", "-d", "--name-only", merge_base, "specs/", cwd=root))
    found = sorted(process_rules.new_spec_dirs(changed, existing))
    if len(found) != 1:
        what = "adds no spec directory (lean path: use `line`)" if not found else f"adds {len(found)}: {', '.join(found)}"
        raise Refused(f"the branch {what}")
    return found[0]


def branch_commits(root: Path, base: str) -> list[tuple[datetime | None, list[tuple[str, str]]]]:
    """The branch's own commits, oldest first, without merges: (author time, [(status, path)])."""
    out = process_rules.git_text("log", "--reverse", "--no-merges", "--no-renames", "--name-status",
                                 "--format=%x00%aI", "HEAD", "--not", base, cwd=root)
    commits = []
    for chunk in out.split("\0")[1:]:
        lines = chunk.splitlines()
        changes = []
        for line in lines[1:]:
            if line:
                status, _, path = line.partition("\t")
                changes.append((status, process_rules.plain_path(path)))
        commits.append((parse_time(lines[0].strip() if lines else None), changes))
    return commits


# --- the record ----------------------------------------------------------------


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def session_starts(tools: list[dict]) -> dict[str, tuple[datetime, str]]:
    """The earliest invocation of each step over the measured tools (the first tool listed wins a tie); a tool
    without sessions on the branch shows nothing (spec 525 FR-001). Holds every step name the tools give."""
    starts: dict[str, tuple[datetime, str]] = {}
    for tool in record_rules.measured_tools({"tools": tools}):
        for step, value in (tool.get("steps") or {}).items():
            moment = parse_time(value)
            if moment is not None and (step not in starts or moment < starts[step][0]):
                starts[step] = (moment, tool["tool"])
    return starts


Commits = list[tuple[datetime | None, list[tuple[str, str]]]]


def artefact_commits(commits: Commits, feature: str) -> dict[str, int]:
    """The commit that ends each step the commits show (ADR-0096 point 2): the first adding spec.md, plan.md
    and tasks.md of the feature, and the first at or after the tasks commit that changes a path outside it."""
    found: dict[str, int] = {}
    for index, (moment, changes) in enumerate(commits):
        added = {path for status, path in changes if status.startswith("A")}
        for step, name in STEP_FILES.items():
            if f"{feature}/{name}" in added and step not in found and moment is not None:
                found[step] = index
    for index, (moment, changes) in enumerate(commits):
        if index < found.get("tasks", 0):
            continue
        if moment is not None and any(not path.startswith(f"{feature}/") for _, path in changes):
            found["implement"] = index
            break
    return found


def commit_windows(commits: Commits, feature: str) -> dict[str, tuple[datetime, datetime]]:
    """(start, end) of each step the commits show: it ends at its artefact commit and starts at the commit
    before it, where the previous piece of work ended; the branch's first commit starts at itself (ADR-0107)."""
    windows: dict[str, tuple[datetime, datetime]] = {}
    for step, index in artefact_commits(commits, feature).items():
        end = commits[index][0]
        before = commits[index - 1][0] if index > 0 else None
        windows[step] = (before if before is not None and before <= end else end, end)
    return windows


def missing_reason(step: str) -> str:
    if step in STEP_FILES:
        return f"no session shows the step and no commit of the branch adds {STEP_FILES[step]}"
    if step == "implement":
        return "no session shows the step and no commit of the branch changes a path outside the spec directory"
    if step == REVIEW:
        return f"no session shows {REVIEW_SKILL} after implement's start and {RECORD_REVIEW} names no round 1 commit on the branch"
    return "no session shows the step and it leaves no file"


def timeline(tools: list[dict], windows: dict[str, tuple[datetime, datetime]],
             review_at: datetime | None = None) -> tuple[list[dict], list[dict]]:
    """The step starts of spec 525 data-model.md "Step start rules": a step's own invocation; else specify's
    feature hook, a commit window raised to the latest earlier start and capped at its artefact commit, or
    review's round 1; else null with a gap."""
    sessions = session_starts(tools)
    steps, gaps = [], []
    latest: datetime | None = None  # the latest start among the earlier steps
    implement: datetime | None = None
    for step in STEPS:
        moment, source = None, None
        own = sessions.get(step)
        if own and not (step == REVIEW and implement is not None and own[0] < implement):
            moment, source = own
        elif step == "specify" and HOOK_STEP in sessions:
            moment, source = sessions[HOOK_STEP][0], HOOK
        elif step in windows:
            start, end = windows[step]
            moment, source = min(max(start, latest) if latest else start, end), COMMITS
        elif step == REVIEW and review_at is not None:
            moment, source = review_at, RECORD_REVIEW
        if moment is None:
            steps.append({"step": step, "at": None, "source": None})
            gaps.append({"tool": COMMITS, "field": f"steps.{step}", "reason": missing_reason(step)})
            continue
        steps.append({"step": step, "at": iso(moment), "source": source})
        latest = moment if latest is None else max(latest, moment)
        if step == "implement":
            implement = moment
    return steps, gaps


def review_start(root: Path, feature: str) -> datetime | None:
    """The author time of the commit that round 1 of the feature's review.md names, when it is on the branch."""
    path = root / feature / RECORD_REVIEW
    sha = record_rules.first_round_sha(path.read_text(encoding="utf-8")) if path.is_file() else None
    if sha is None or subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"], cwd=root,
                                     capture_output=True).returncode != 0:
        return None
    return parse_time(process_rules.git_text("log", "-1", "--format=%aI", sha, cwd=root).strip())


def summary_of(root: Path, branch: str, base: str, homes: dict[str, Path | None], now: datetime | None,
               away: timedelta) -> dict:
    repo = from_git(str(root), branch, base)
    registry = adapters()
    summary = measure([registry[tool](homes.get(tool)) for tool in sorted(registry)], repo, branch, now=now, away=away)
    if summary.get("version") not in SUMMARY_VERSIONS:
        raise Refused(f"the session sources give a summary of version {summary.get('version')}; "
                      f"this record knows {', '.join(map(str, SUMMARY_VERSIONS))}")
    return summary


def build(root: Path, branch: str, base: str, feature: str, summary: dict) -> dict:
    name = feature.split("/", 1)[1]
    steps, gaps = timeline(summary["tools"], commit_windows(branch_commits(root, base), feature),
                           review_start(root, feature))
    return {
        "schema": SCHEMA,
        "version": VERSION,
        "feature": name,
        "branch": branch,
        "base": base,
        "head": process_rules.git_text("rev-parse", "HEAD", cwd=root).strip(),
        "measured_at": summary["measured_at"],
        "away_minutes": summary["away_minutes"],
        "summary_version": summary["version"],
        "tools": summary["tools"],
        "steps": steps,
        "gaps": summary["gaps"] + gaps,
    }


# --- the Usage: line ------------------------------------------------------------


def duration(seconds: object) -> str:
    if not isinstance(seconds, int) or isinstance(seconds, bool):
        return "unknown"
    return f"{seconds // 3600}h{seconds % 3600 // 60:02d}m"


def count(value: object) -> str:
    return str(value) if isinstance(value, int) and not isinstance(value, bool) else "unknown"


def all_usage(part: dict) -> dict:
    """The part's `totals.all` usage block, or {} when the part has none."""
    totals = part.get("totals")
    usage = totals.get("all") if isinstance(totals, dict) else None
    return usage if isinstance(usage, dict) else {}


def tokens(usage: dict) -> int | None:
    values = [usage.get(key) for key in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")]
    return sum(values) if all(isinstance(v, int) and not isinstance(v, bool) for v in values) else None


def segment(tool: dict) -> str:
    attributed, unattributed = tool.get("attributed") or {}, tool.get("unattributed") or {}
    models = ",".join(sorted(attributed.get("models") or {})) or "unknown"
    usage = all_usage(attributed)
    later = "0h00m" if not unattributed.get("sessions") else duration(unattributed.get("active_seconds"))
    return (f"{tool['tool']} {models} {count(tokens(usage))} tokens, "
            f"{count(usage.get('requests'))} requests, active {duration(attributed.get('active_seconds'))}, "
            f"waiting {duration(attributed.get('waiting_seconds'))}, unattributed {later}")


def usage_line(tools: list[dict]) -> str:
    measured = [tool for tool in tools if tool.get("status") == "measured"]
    if not measured:
        return "Usage: unknown (" + ", ".join(f"{tool['tool']} {tool.get('status')}" for tool in tools) + ")"
    return "Usage: " + "; ".join(segment(tool) for tool in measured)


# --- check ------------------------------------------------------------------------


problems = record_rules.problems  # versions 1 and 2 (ADR-0107)


def step_notes(record: dict, review: str = RECORD_REVIEW, text: str = "") -> list[str]:
    """The Spec Kit steps of the record as CI `Review record` judges them (FR-64, ADR-0107): first what CI fails –
    one line per step not invoked and not overridden in the review record's `## Spec Kit steps` (`text`), and the
    problems of the section's lines – then the unverified steps and the overrides. `af-pr` stops on the first
    kind (`was not invoked`, `## Spec Kit steps`)."""
    overrides, problems = record_rules.step_overrides(review, text)
    failures, warnings, notes = record_rules.step_report(record, overrides, review)
    return failures + problems + warnings + notes


# --- command ----------------------------------------------------------------------


def parser() -> argparse.ArgumentParser:
    main_parser = argparse.ArgumentParser(prog="python3 scripts/execution_record.py",
                                          description="The execution record of a branch (FR-38, ADR-0096).")
    commands = main_parser.add_subparsers(dest="command", required=True)
    for name, text in (("write", "write specs/<feature>/usage.json and print its Usage: line"),
                       ("line", "print the Usage: line only (the lean path)")):
        sub = commands.add_parser(name, help=text, description=text)
        sub.add_argument("--base", help="the pull request's base (default: origin/develop, else develop)")
        sub.add_argument("--repo", default=".", help="a directory of the repository (default: .)")
        sub.add_argument("--claude-home", type=Path, help="Claude Code's home (default: $CLAUDE_CONFIG_DIR or ~/.claude)")
        sub.add_argument("--copilot-home", type=Path, help="Copilot's home (default: $COPILOT_HOME or ~/.copilot)")
        sub.add_argument("--now", help="the measurement time, ISO 8601 (default: now)")
        sub.add_argument("--away-minutes", type=int, default=round(AWAY.total_seconds() / 60),
                         help="the away threshold in minutes (default: %(default)s)")
    check = commands.add_parser("check", help="check that a file is an execution record of this version")
    check.add_argument("file", type=Path)
    return main_parser


def run_check(path: Path) -> int:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"{PREFIX} {path}: cannot be read as JSON: {error}", file=sys.stderr)
        return 1
    found = problems(record)
    for problem in found:
        print(f"{PREFIX} {path}: {problem}", file=sys.stderr)
    if not found:
        print(f"{PREFIX} {path}: ok ({SCHEMA} version {record['version']})")
    return 1 if found else 0


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "check":
        return run_check(args.file)
    if args.away_minutes <= 0:
        print(f"{PREFIX} --away-minutes must be positive", file=sys.stderr)
        return 2
    now = None
    if args.now:
        now = parse_time(args.now)
        if now is None:
            print(f"{PREFIX} --now is not an ISO 8601 time: {args.now}", file=sys.stderr)
            return 2
    try:
        root = toplevel(args.repo)
        branch = work_branch(root)
        base = pick_base(root, args.base)
        feature = feature_dir(root, base) if args.command == "write" else None
        summary = summary_of(root, branch, base, {"claude-code": args.claude_home, "copilot": args.copilot_home},
                             now, timedelta(minutes=args.away_minutes))
        if feature is not None:
            record = build(root, branch, base, feature, summary)
            target = root / feature / RECORD
            target.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"{PREFIX} wrote {feature}/{RECORD}; commit it alone: chore: #<issue> record the execution record",
                  file=sys.stderr)
            review = root / feature / RECORD_REVIEW
            text = review.read_text(encoding="utf-8") if review.is_file() else ""
            for note in step_notes(record, f"{feature}/{RECORD_REVIEW}", text):
                print(f"{PREFIX} {note}", file=sys.stderr)
    except (Refused, RepoError, process_rules.QuotedPath) as error:
        print(f"{PREFIX} {error}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as error:
        print(f"{PREFIX} git {' '.join(error.cmd[1:])} failed: {(error.stderr or '').strip()}", file=sys.stderr)
        return 2
    print(usage_line(summary["tools"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
