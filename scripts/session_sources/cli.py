"""`python3 scripts/session_sources`: print the branch summary as JSON; writes no file (spec 468 FR-007)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import timedelta
from pathlib import Path

from .aggregate import AWAY, measure
from .model import adapters, parse_time
from .repo import RepoError, current_branch, from_git, from_map


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 scripts/session_sources",
        description="Measure a branch from the agent tools' local session records (ADR-0095).")
    parser.add_argument("--branch", help="the branch to measure (default: the current branch)")
    parser.add_argument("--repo", default=".", help="a directory of the repository (default: .)")
    parser.add_argument("--repo-map", type=Path,
                        help="a JSON description of the repository instead of git (fixtures)")
    parser.add_argument("--base", help="the base branch for the fork point (default: origin/develop, develop)")
    parser.add_argument("--tool", action="append", choices=sorted(adapters()),
                        help="a tool to measure, repeatable (default: every tool)")
    parser.add_argument("--away-minutes", type=int, default=round(AWAY.total_seconds() / 60),
                        help="the away threshold in minutes (default: %(default)s)")
    parser.add_argument("--claude-home", type=Path, help="Claude Code's home (default: $CLAUDE_CONFIG_DIR or ~/.claude)")
    parser.add_argument("--copilot-home", type=Path, help="Copilot's home (default: $COPILOT_HOME or ~/.copilot)")
    parser.add_argument("--now", help="the measurement time, ISO 8601 (default: now)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.away_minutes <= 0:
        parser.error("--away-minutes must be positive")
    now = None
    if args.now:
        now = parse_time(args.now)
        if now is None:
            parser.error(f"--now is not an ISO 8601 time: {args.now}")
    try:
        if args.repo_map:
            if not args.branch:
                parser.error("--repo-map needs --branch")
            branch, repo = args.branch, from_map(args.repo_map)
        else:
            branch = args.branch or current_branch(args.repo)
            repo = from_git(args.repo, branch, args.base)
    except RepoError as error:
        print(f"session_sources: {error}", file=sys.stderr)
        return 2
    homes = {"claude-code": args.claude_home, "copilot": args.copilot_home}
    registry = adapters()
    sources = [registry[tool](homes.get(tool)) for tool in (args.tool or sorted(registry))]
    summary = measure(sources, repo, branch, now=now, away=timedelta(minutes=args.away_minutes))
    json.dump(summary, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0
