#!/usr/bin/env python3
"""next_id – the next free document ID across parallel branches (core ADR-0069).

Usage: python3 scripts/next_id.py [--kind ADR|FR|NFR|CR|E|US|T] [--json] [--offline] [--root DIR]

Parallel pull requests used to take the same next ADR, FR or CR number; union merge keeps both
rows (ADR-0003) and CI saw the clash only after the merge train updated the second branch. This
prints, per kind, one above the highest ID found in:
- `origin/develop` (or the local `develop` when there is no remote branch),
- the working tree (the current branch's own new IDs),
- the head of every open pull request (`gh pr list`): ADR numbers from the paths it changes,
  and the registers it changes (`docs/requirements/requirements.md`,
  `docs/requirements/changes.md`, `docs/roadmap.md`) read at its head with `gh api`.
IDs of branches not pushed yet are invisible here: whoever coordinates parallel sessions
allocates them (AGENTS.md). Deprecated rows, dropped items and rejected ADRs keep their IDs.

Without GitHub (`--offline`, `gh` missing or failing) it prints the local result and says that
open pull requests were not read. Never writes. Exit 0; 2 outside a git repository or on an ADR
file name git quotes even with core.quotepath=off (#203 E-3).
Standard library only; products receive this file as a managed copy, with scripts/ci/process_rules.py.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # never leave __pycache__ in a product's scripts/ci
sys.path.insert(0, str(Path(__file__).resolve().parent / "ci"))
import process_rules  # noqa: E402  (paths from git: core.quotepath=off, #203 E-3)

ADR_DIR = "docs/adr"
REGISTER = "docs/requirements/requirements.md"
CHANGES = "docs/requirements/changes.md"
ROADMAP = "docs/roadmap.md"
BASE = "develop"
GH_TIMEOUT = 20
PR_LIMIT = 200
ADR_PATH = re.compile(r"(?:^|/)ADR-(\d{4})-[^/]*\.md$")
# kind -> (file, row pattern of its first cell, width of the number, prefix)
KINDS: dict[str, tuple[str, re.Pattern[str], int, str]] = {
    "FR": (REGISTER, re.compile(r"^\|\s*FR-(\d+)\s*\|", re.M), 2, "FR-"),
    "NFR": (REGISTER, re.compile(r"^\|\s*NFR-(\d+)\s*\|", re.M), 2, "NFR-"),
    "CR": (CHANGES, re.compile(r"^\|\s*CR-(\d+)\s*\|", re.M), 3, "CR-"),
    "E": (ROADMAP, re.compile(r"^\|\s*E(\d+)\s*\|", re.M), 0, "E"),
    "US": (ROADMAP, re.compile(r"^\|\s*US-(\d+)[a-z]?\s*\|", re.M), 2, "US-"),
    "T": (ROADMAP, re.compile(r"^\|\s*T-(\d+)[a-z]?\s*\|", re.M), 2, "T-"),
}
ORDER = ("ADR", "FR", "NFR", "CR", "E", "US", "T")


class NotARepository(Exception):
    pass


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def label(kind: str, number: int) -> str:
    if kind == "ADR":
        return f"ADR-{number:04d}"
    _, _, width, prefix = KINDS[kind]
    return f"{prefix}{number:0{width}d}" if width else f"{prefix}{number}"


def numbers_in(kind: str, text: str) -> set[int]:
    return {int(match) for match in KINDS[kind][1].findall(text)}


class Highest:
    """The highest number per kind and where it was found."""

    def __init__(self) -> None:
        self.found: dict[str, tuple[int, str]] = {}

    def add(self, kind: str, numbers: set[int], source: str) -> None:
        if numbers and max(numbers) > self.found.get(kind, (0, ""))[0]:
            self.found[kind] = (max(numbers), source)

    def add_texts(self, texts: dict[str, str], source: str) -> None:
        for kind, (file, _, _, _) in KINDS.items():
            if file in texts:
                self.add(kind, numbers_in(kind, texts[file]), source)


def base_ref() -> str | None:
    for ref in (f"origin/{BASE}", BASE):
        if git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode == 0:
            return ref
    return None


def read_base(highest: Highest) -> str | None:
    ref = base_ref()
    if ref is None:
        return None
    try:
        listed = process_rules.git_paths("ls-tree", "--name-only", f"{ref}:{ADR_DIR}")
    except subprocess.CalledProcessError:
        listed = []  # no docs/adr on the base
    highest.add("ADR", {int(m.group(1)) for line in listed if (m := ADR_PATH.search(line))}, ref)
    texts = {}
    for file in (REGISTER, CHANGES, ROADMAP):
        shown = git("show", f"{ref}:{file}")
        if shown.returncode == 0:
            texts[file] = shown.stdout
    highest.add_texts(texts, ref)
    return ref


def read_tree(highest: Highest) -> None:
    adr_dir = Path(ADR_DIR)
    if adr_dir.is_dir():
        highest.add("ADR", {int(m.group(1)) for p in adr_dir.iterdir() if (m := ADR_PATH.search(p.name))}, "working tree")
    texts = {file: Path(file).read_text(encoding="utf-8") for file in (REGISTER, CHANGES, ROADMAP) if Path(file).is_file()}
    highest.add_texts(texts, "working tree")


def gh(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["gh", *args], capture_output=True, text=True, timeout=GH_TIMEOUT)


def read_pull_requests(highest: Highest) -> tuple[str | None, list[str]]:
    """Open pull requests' heads. Returns (why they could not be read, or None; warnings)."""
    try:
        listed = gh("pr", "list", "--state", "open", "--limit", str(PR_LIMIT), "--json", "number,headRefOid,files")
    except FileNotFoundError:
        return "gh is not installed", []
    except subprocess.TimeoutExpired:
        return "gh timed out", []
    if listed.returncode != 0:
        return f"gh pr list failed: {(listed.stderr.strip().splitlines() or ['no message'])[0]}", []
    try:
        pulls = json.loads(listed.stdout)
    except json.JSONDecodeError:
        return "unexpected gh output", []
    warnings: list[str] = []
    if len(pulls) >= PR_LIMIT:
        warnings.append(f"{PR_LIMIT} open pull requests listed, the limit: later ones were not read")
    for pull in sorted(pulls, key=lambda p: p["number"]):
        source = f"#{pull['number']}"
        paths = [entry.get("path", "") for entry in pull.get("files") or []]
        highest.add("ADR", {int(m.group(1)) for path in paths if (m := ADR_PATH.search(path))}, source)
        texts = {}
        for file in (REGISTER, CHANGES, ROADMAP):
            if file not in paths:
                continue
            try:
                shown = gh("api", "-H", "Accept: application/vnd.github.raw",
                           f"repos/{{owner}}/{{repo}}/contents/{file}?ref={pull['headRefOid']}")
            except subprocess.TimeoutExpired:
                shown = None
            if shown is None or shown.returncode != 0:
                warnings.append(f"{source}: {file} at its head could not be read; skipped")
                continue
            texts[file] = shown.stdout
        highest.add_texts(texts, source)
    return None, warnings


def collect(offline: bool) -> dict:
    if git("rev-parse", "--is-inside-work-tree").returncode != 0:
        raise NotARepository("not a git repository")
    highest = Highest()
    base = read_base(highest)
    read_tree(highest)
    unread, warnings = ("offline", []) if offline else read_pull_requests(highest)
    result = {}
    for kind in ORDER:
        number, source = highest.found.get(kind, (0, None))
        result[kind] = {"highest": label(kind, number) if number else None, "next": label(kind, number + 1), "source": source}
    return {"base": base, "ids": result, "pull_requests": unread is None, "unread": unread, "warnings": warnings}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--kind", choices=ORDER, help="print only this kind")
    parser.add_argument("--json", action="store_true", help="print a JSON document")
    parser.add_argument("--offline", action="store_true", help="do not read open pull requests")
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root (default: .)")
    args = parser.parse_args(argv)
    try:
        os.chdir(args.root)
    except OSError as error:
        print(f"next_id: cannot enter {args.root}: {error.strerror}", file=sys.stderr)
        return 2
    try:
        state = collect(args.offline)
    except (NotARepository, process_rules.QuotedPath) as error:
        print(f"next_id: {error}", file=sys.stderr)
        return 2
    except FileNotFoundError as error:
        if error.filename != "git":
            raise
        print("next_id: git is not installed", file=sys.stderr)
        return 2
    kinds = [args.kind] if args.kind else list(ORDER)
    if args.json:
        state["ids"] = {kind: state["ids"][kind] for kind in kinds}
        print(json.dumps(state, indent=2, sort_keys=True))
        return 0
    for kind in kinds:
        entry = state["ids"][kind]
        seen = f"highest {entry['highest']} on {entry['source']}" if entry["highest"] else "none yet"
        print(f"{entry['next']}  ({seen})")
    for warning in state["warnings"]:
        print(f"warning: {warning}", file=sys.stderr)
    if state["unread"]:
        print(f"open pull requests not read: {state['unread']}", file=sys.stderr)
    if state["base"] is None:
        print(f"neither origin/{BASE} nor {BASE} exists: only the working tree was read", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
