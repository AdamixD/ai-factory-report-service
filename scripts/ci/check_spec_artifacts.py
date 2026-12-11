#!/usr/bin/env python3
"""Spec artefacts check: lean path or full Spec Kit path (NFR-10, ADR-0019, ADR-0060).

A pull request into develop that changes only docs/ and the root CHANGELOG.md
(the release-prep pull request, ADR-0060) takes the lean path. Any other change must add exactly one new spec directory specs/<name>/ with
spec.md, plan.md and tasks.md. Spec directories that exist on the merge base are
immutable. The spec.md of a new spec directory has a non-empty `## Sources`
section: a table row other than the template placeholder, or a line
`None – <reason>` (ADR-0027). With `external-tracker: jira` in the head's .factory/factory.yaml,
the section also holds a line `**Jira**: <keys of jira.project, comma-separated, or –>` naming the
Jira intake ticket the work comes from (core FR-57, ADR-0079; spec 449). Pull requests into another branch (main) are
skipped. A sync pull request from core is skipped when scripts/ci/sync_exemption.py
finds it exempt (branch sync/<issue>-core-vX.Y.Z, the lock's tag, only files owned by sync;
ADR-0064; the required job `Core sync` checks their content; product CI puts the merge
base's helper next to this script, and without one nothing is exempt); any other sync/ head
is checked like any other (core ADR-0042). The skip and the new spec directories are the
rules of scripts/ci/process_rules.py (core ADR-0065).

Changed paths come from `git diff --name-only --no-renames <merge base> <head>`, so a rename counts
at its old and its new path; they are read through `process_rules.git_paths` (core.quotepath=off,
UTF-8, #203 E-3).

Usage: check_spec_artifacts.py --base REV [--head REV] [--target-branch NAME] [--head-branch NAME]
Exit code 0 = ok, 1 = problems found, 2 = usage or git error. Standard library only.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import process_rules  # noqa: E402

REQUIRED = ("spec.md", "plan.md", "tasks.md")
LEAN_PREFIX = "docs/"
LEAN_FILES = frozenset({"CHANGELOG.md"})  # root only (NFR-10, ADR-0060)
CHECKED_TARGET = process_rules.INTEGRATION
MAX_LISTED = 10
PREFIX = "Spec artefacts:"
SOURCES_HEADING = re.compile(r"^## Sources(\s+\*\(mandatory\)\*)?\s*$")
NONE_LINE = re.compile(r"^None\s+[–-]\s+\S")
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
PLACEHOLDER = re.compile(r"^\[.*\]$")
SEPARATOR = re.compile(r"^:?-{3,}:?$")
JIRA_LINE = re.compile(r"^\*\*Jira\*\*:\s*(.*?)\s*$")
NO_TICKET = ("–", "-")
PROFILE = ".factory/factory.yaml"


PROFILE_KEY = re.compile(r"^\s*([A-Za-z0-9_.-]+):(?:\s+(.*))?$")
PROJECT_KEY = re.compile(r"[A-Z][A-Z0-9_]{1,9}")


def _scalar(raw: str) -> str:
    """A YAML scalar as the profile rules read it: a quoted string, or the text before a comment."""
    raw = raw.strip()
    if raw and raw[0] in "\"'":
        end = raw.find(raw[0], 1)
        return raw[1:end] if end > 0 else raw[1:]
    return re.sub(r"(^|\s+)#.*$", "", raw).strip()


def jira_project(profile: str | None) -> str | None:
    """The `jira.project` of a profile with `external-tracker: jira`, or None while the overlay is off.
    Read line by line as the profile rules of US-34 read it (blank and comment lines skipped, top-level
    keys at column 0, the `jira:` block indented by 2); CI never imports the bot (ADR-0078), so they are
    read here, and a test keeps both readers equal. A profile that turns the overlay on without a valid
    project key fails closed (RuntimeError)."""
    if not profile:
        return None
    top: dict[str, str] = {}
    block: dict[str, str] = {}
    section = None
    for line in profile.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        match = PROFILE_KEY.match(line.rstrip())
        if indent == 0:
            section = match.group(1) if match else None
            if section in ("external-tracker", "jira"):
                top[section] = _scalar(match.group(2) or "")
        elif section == "jira" and indent == 2 and match:
            block[match.group(1)] = _scalar(match.group(2) or "")
    if top.get("external-tracker") != "jira":
        return None
    project = block.get("project", "")
    if not PROJECT_KEY.fullmatch(project):
        raise RuntimeError("external-tracker: jira without a valid jira.project: the '**Jira**' line cannot be "
                           "checked (core FR-57)")
    return project


def jira_problem(text: str, project: str) -> str | None:
    """Why the `**Jira**` line of a spec's Sources is missing or wrong, or None (core FR-57)."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if SOURCES_HEADING.match(line)), None)
    if start is None:
        return None  # sources_problem names the missing section
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    body = COMMENT.sub("", "\n".join(lines[start + 1:end]))
    found = next((m for m in (JIRA_LINE.match(line.strip()) for line in body.splitlines()) if m), None)
    if found is None:
        return (f"no '**Jira**:' line in the Sources section (external-tracker: jira): name the Jira intake "
                f"ticket the work comes from ({project}-123) or '–' (core FR-57)")
    value = found.group(1)
    if value in NO_TICKET:
        return None
    keys = [key.strip() for key in value.split(",")]
    key = re.compile(rf"{re.escape(project)}-[1-9]\d*")
    if not all(key.fullmatch(k) for k in keys):
        return (f"the '**Jira**:' line names '{value}': give keys of the project {project} "
                f"({project}-123, comma-separated) or '–' (core FR-57)")
    return None


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def exists(rev: str, path: str) -> bool:
    return subprocess.run(["git", "cat-file", "-e", f"{rev}:{path}"], capture_output=True).returncode == 0


def sources_problem(text: str) -> str | None:
    """Why the `## Sources` section of a spec is missing or empty, or None."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if SOURCES_HEADING.match(line)), None)
    if start is None:
        return "no '## Sources' section (spec template of preset ai-factory-base)"
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    body = COMMENT.sub("", "\n".join(lines[start + 1:end]))
    rows: list[list[str]] = []
    for line in (raw.strip() for raw in body.splitlines()):
        if NONE_LINE.match(line):
            return None
        if line.startswith("|"):
            rows.append([cell.strip() for cell in line.strip("|").split("|")])
    for cells in rows[1:]:  # rows[0] is the header
        if all(SEPARATOR.match(cell) for cell in cells):
            continue
        if any(cell and not PLACEHOLDER.match(cell) for cell in cells):
            return None
    return "the Sources section is empty or still the template placeholder (add a row or 'None – <reason>')"


existing_spec_dirs = process_rules.existing_spec_dirs  # the merge base's specs/<name>: immutable for the branch


def classify(changed: list[str], existing: set[str]) -> tuple[list[str], set[str], list[str]]:
    """(paths outside docs/, specs/ and the root CHANGELOG.md, new spec directories, problems)
    of a branch's changed paths.

    The lean path (ADR-0019, ADR-0060) is a branch whose changes are all under docs/ or the root
    CHANGELOG.md: no outside paths,
    no new spec directory and no problem. `check` reports the problems; `scripts/factory_status.py`
    uses the same function and counts any of the three as the full path, so the router and this
    check agree on what fails.
    """
    problems: list[str] = []
    outside: list[str] = []
    new_dirs = process_rules.new_spec_dirs(changed, existing)
    for path in changed:
        if path.startswith(LEAN_PREFIX) or path in LEAN_FILES:
            continue
        if not path.startswith("specs/"):
            outside.append(path)
            continue
        parts = path.split("/")
        if len(parts) < 3:
            problems.append(f"{path}: not in a spec directory specs/<name>/")
            continue
        if "/".join(parts[:2]) in existing:
            problems.append(f"{path}: spec directory exists on the base; specs are immutable (constitution II)")
    return outside, new_dirs, problems


def spec_problems(new_dirs: set[str], read: Callable[[str], str | None]) -> list[str]:
    """Problems of the new spec directories: more than one, a missing artefact, an empty Sources.

    `read(path)` returns a file's text or None when it does not exist: this check reads the
    head commit, `scripts/factory_status.py` the working tree, so both report the same rule.
    """
    problems: list[str] = []
    try:
        project = jira_project(read(PROFILE)) if new_dirs else None
    except RuntimeError as error:
        problems.append(str(error))
        project = None
    if len(new_dirs) > 1:
        problems.append(f"more than one new spec directory: {', '.join(sorted(new_dirs))}")
    for directory in sorted(new_dirs):
        for name in REQUIRED:
            if read(f"{directory}/{name}") is None:
                problems.append(f"{directory}: missing {name}")
        spec = read(f"{directory}/spec.md")
        if spec is not None:
            problem = sources_problem(spec)
            if problem:
                problems.append(f"{directory}/spec.md: {problem}")
            problem = jira_problem(spec, project) if project else None
            if problem:
                problems.append(f"{directory}/spec.md: {problem}")
    return problems


def check(base: str, head: str) -> tuple[list[str], str]:
    """Return (problems, summary of the path taken)."""
    merge_base = git("merge-base", base, head).strip()
    changed = process_rules.git_paths("diff", "--name-only", "--no-renames", merge_base, head)
    outside, new_dirs, problems = classify(changed, existing_spec_dirs(merge_base))
    problems += spec_problems(new_dirs, lambda path: git("show", f"{head}:{path}") if exists(head, path) else None)
    if outside and not new_dirs:
        listed = outside[:MAX_LISTED]
        more = f" … and {len(outside) - MAX_LISTED} more" if len(outside) > MAX_LISTED else ""
        problems.append(
            "changes outside docs/ and the root CHANGELOG.md need a new spec directory with "
            f"{', '.join(REQUIRED)} (core ADR-0019, NFR-10): {', '.join(listed)}{more}"
        )

    if new_dirs:
        summary = f"full path ({', '.join(sorted(new_dirs))})"
    else:
        summary = f"lean path (docs/ and the root CHANGELOG.md only, {len(changed)} files)"
    return problems, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="base revision, e.g. origin/develop")
    parser.add_argument("--head", default="HEAD", help="head revision (default HEAD)")
    parser.add_argument("--target-branch", default=CHECKED_TARGET, help="branch the pull request merges into")
    parser.add_argument("--head-branch", default="", help="pull request branch")
    args = parser.parse_args(argv)

    try:
        reason = process_rules.skip_reason(args.base, args.head, args.target_branch, args.head_branch)
        if reason:
            print(f"{PREFIX} skipped ({reason})")
            return 0
        problems, summary = check(args.base, args.head)
    except subprocess.CalledProcessError as exc:
        print(f"{PREFIX} git {' '.join(exc.cmd[1:])} failed: {exc.stderr.strip()}", file=sys.stderr)
        return 2
    except process_rules.QuotedPath as exc:
        print(f"{PREFIX} {exc}", file=sys.stderr)
        return 2

    if problems:
        for problem in problems:
            print(f"{PREFIX} {problem}", file=sys.stderr)
        return 1
    print(f"{PREFIX} {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
