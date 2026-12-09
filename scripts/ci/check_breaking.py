#!/usr/bin/env python3
"""A breaking change carries `!` (CI `Commit messages`, NFR-12, GR-GIT-009, core ADR-0074).

Core ADR-0074 defines a breaking change: a change after which a consumer that worked before
needs a change of its own to keep working. The consumers of core are the products that sync
it; the consumers of a product are its API clients, its data in production and its operators.
This check reads the diff of a pull request (`--base`, compared from the merge base) for the
signals of that definition that a script can see, chosen by `kind:` of `.factory/factory.yaml`:

core (`kind: core`):
  FAIL  S1 the expected DDL of an unchanged model changes: `<dir>/expected/schema.sql` beside
        `<dir>/data-model.md`, or `<dir>/docs/generated/schema.sql` beside
        `<dir>/docs/data-model.md` (core ADR-0068 point 6: products need a migration)
  FAIL  S2 a managed path goes: a `to:` of a `managed:` list in `stacks/*/stack.yaml`, or a
        policy domain (`policies/<domain>/POLICY.md`, its generated rules file)
  FAIL  S3 a skill or an agent goes: `skills/<name>/SKILL.md`, `agents/af-<name>.md`
  FAIL  S4 a capability goes from a stack package's `provides:`
  WARN  W1 a workflow or a check products run changes: a workflow, a script under `scripts/ci/`
        or a `scripts/data_model*.py` that a `managed:` list names, or a workflow or a script
        under `stacks/*/managed/`
  WARN  W2 a schema products validate against changes (`stacks/common/managed/*.schema.json`)
  WARN  W3 a policy gains a MUST rule (a check a product's CI may run)
  WARN  W4 the reading of `.factory/factory.yaml` changes (`generator/factory/profile.py`)
  WARN  W5 the expected DDL changes together with its model (S1 cannot tell)

product (`kind: product`):
  FAIL  P1 `docs/generated/schema.sql` drops a table or a column, changes a column's type,
        makes an existing column NOT NULL, or adds a NOT NULL column without a default to an
        existing table (a change outside expand/contract, core ADR-0039)
  WARN  P2 the API canon `contracts/openapi.yaml` changes (the `fastapi` gate
        `oasdiff breaking` fails a breaking change from contract 1.0.0, core ADR-0039)
  WARN  P3 a variable goes from `.env.example`

A title with `!` (`<type>[(scope)]!: #<issue> ...`) passes and lists the signals as notices. A
title without it fails on a FAIL signal unless the description has a line
`Not breaking: <reason>`, which review weighs; a WARN signal is an annotation only.

Usage: check_breaking.py --title TEXT --base REF [--head REF] [--body TEXT | --body-file PATH]
                         [--config .factory/factory.yaml]
Exit code 0 = ok, 1 = a FAIL signal without `!` or `Not breaking:`, 2 = usage or git error.
Standard library only.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from process_rules import QuotedPath, git_paths, git_status_paths, git_text  # noqa: E402

MARKED = re.compile(r"^[a-z]+(?:\([^)]*\))?!: ")
WAIVER = re.compile(r"^Not breaking: *\S", re.MULTILINE)
KIND = re.compile(r"^kind:\s*([a-z]+)", re.MULTILINE)
MANAGED_TO = re.compile(r"^\s*-\s*\{[^}]*\bto:\s*([^,}\s]+)", re.MULTILINE)
MANAGED_FROM = re.compile(r"^\s*-\s*\{\s*from:\s*([^,}\s]+)", re.MULTILINE)
RUN_IN_CI = re.compile(r"(?:.*\.ya?ml|scripts/ci/.*|scripts/data_model[^/]*\.py)")
STACK_RUN_IN_CI = re.compile(r"stacks/[^/]+/managed/(?:.*\.ya?ml|(?:.*/)?scripts/.*)")
PROVIDES = re.compile(r"^provides:\s*\[([^\]]*)\]", re.MULTILINE)
MUST = re.compile(r"^\*\*MUST\*\*", re.MULTILINE)
SCHEMA = "docs/generated/schema.sql"
CANON = "contracts/openapi.yaml"
ENV_EXAMPLE = ".env.example"


@dataclass(frozen=True)
class Signal:
    level: str  # FAIL or WARN
    ident: str
    text: str


def show(rev: str, path: str) -> str | None:
    """The file at a revision, decoded as UTF-8 whatever the locale, or None when it does not exist."""
    done = subprocess.run(["git", "show", f"{rev}:{path}"], capture_output=True, encoding="utf-8",
                          errors="replace")
    return done.stdout if done.returncode == 0 else None


class Diff:
    """The changed paths of `base...head` (from the merge base), with their contents."""

    def __init__(self, base: str, head: str):
        self.base = git_text("merge-base", base, head).strip()
        self.head = head
        self.status = {path: status[0] for status, path in
                       git_status_paths("diff", "--no-renames", "--name-status", self.base, head)}

    def changed(self, path: str) -> bool:
        return path in self.status

    def deleted(self) -> list[str]:
        return sorted(p for p, s in self.status.items() if s == "D")

    def old(self, path: str) -> str | None:
        return show(self.base, path)

    def new(self, path: str) -> str | None:
        return show(self.head, path)


# --- core signals ---------------------------------------------------------------------------

def ddl_model(path: str) -> list[str] | None:
    """The model and config files a generated DDL fixture is made from, or None."""
    p = PurePosixPath(path)
    if p.name != "schema.sql":
        return None
    if p.parent.name == "expected":
        root = p.parent.parent
        return [str(root / "data-model.md"), str(root / "factory.yaml")]
    if p.parent.name == "generated" and p.parent.parent.name == "docs":
        root = p.parent.parent.parent
        return [str(root / "docs" / "data-model.md"), str(root / ".factory" / "factory.yaml")]
    return None


def core_signals(diff: Diff) -> list[Signal]:
    signals: list[Signal] = []
    for path, status in sorted(diff.status.items()):
        inputs = ddl_model(path)
        if inputs is None or status != "M" or diff.old(inputs[0]) is None:
            continue
        if any(diff.changed(i) for i in inputs):
            signals.append(Signal("WARN", "W5", f"{path} changes together with its model; if the "
                                  "generator's output changed, products need a migration (core ADR-0068)"))
        else:
            signals.append(Signal("FAIL", "S1", f"{path}: the generated DDL of an unchanged model "
                                  "changes; products need a migration (core ADR-0068 point 6)"))

    for path in sorted(p for p in diff.status if re.fullmatch(r"stacks/[^/]+/stack\.yaml", p)):
        old, new = diff.old(path) or "", diff.new(path) or ""
        for gone in sorted(set(MANAGED_TO.findall(old)) - set(MANAGED_TO.findall(new))):
            signals.append(Signal("FAIL", "S2", f"{path}: managed path {gone} goes from products"))
        old_caps = {c.strip() for m in PROVIDES.findall(old) for c in m.split(",") if c.strip()}
        new_caps = {c.strip() for m in PROVIDES.findall(new) for c in m.split(",") if c.strip()}
        for gone in sorted(old_caps - new_caps):
            signals.append(Signal("FAIL", "S4", f"{path}: capability {gone} goes from provides:"))

    for path in diff.deleted():
        if re.fullmatch(r"policies/[^/]+/POLICY\.md", path):
            signals.append(Signal("FAIL", "S2", f"{path} goes, and with it the generated rules file of products"))
        elif re.fullmatch(r"skills/[^/]+/SKILL\.md", path) or re.fullmatch(r"agents/af-[^/]+\.md", path):
            signals.append(Signal("FAIL", "S3", f"{path} goes; a product's process may call it"))

    managed_from: set[str] = set()
    for stack in git_paths("ls-tree", "-r", "--name-only", diff.head, "--", "stacks"):
        if re.fullmatch(r"stacks/[^/]+/stack\.yaml", stack):
            managed_from.update(MANAGED_FROM.findall(diff.new(stack) or ""))
    for path, status in sorted(diff.status.items()):
        if status == "D":
            continue
        if STACK_RUN_IN_CI.fullmatch(path) or (path in managed_from and RUN_IN_CI.fullmatch(path)):
            signals.append(Signal("WARN", "W1", f"{path}: products run it in CI; is a product's CI stricter now?"))
        elif re.fullmatch(r"stacks/common/managed/[^/]+\.schema\.json", path):
            signals.append(Signal("WARN", "W2", f"{path}: a schema products validate against changes"))
        elif re.fullmatch(r"policies/[^/]+/POLICY\.md", path):
            if len(MUST.findall(diff.new(path) or "")) > len(MUST.findall(diff.old(path) or "")):
                signals.append(Signal("WARN", "W3", f"{path} gains a MUST rule; does a product's CI check it?"))
        elif path == "generator/factory/profile.py":
            signals.append(Signal("WARN", "W4", f"{path}: the reading of .factory/factory.yaml changes; "
                                  "is a key renamed, removed or newly required?"))
    return signals


# --- product signals ------------------------------------------------------------------------

def ddl_tables(text: str) -> dict[str, dict[str, tuple[str, bool, bool]]]:
    """Tables of generated DDL: column -> (type, NOT NULL, has a default or identity)."""
    tables: dict[str, dict[str, tuple[str, bool, bool]]] = {}
    current: dict[str, tuple[str, bool, bool]] | None = None
    for line in text.splitlines():
        if m := re.match(r"CREATE TABLE (\S+) \($", line):
            current = tables.setdefault(m.group(1), {})
        elif line.startswith(");"):
            current = None
        elif current is not None and (m := re.match(r"    (\w+) (.+?),?$", line)):
            name, rest = m.group(1), m.group(2)
            if name == "CONSTRAINT":
                continue
            kind = re.split(r" (?:GENERATED|DEFAULT|NOT NULL|NULL|REFERENCES|PRIMARY|UNIQUE|CHECK)\b", rest)[0]
            current[name] = (kind.strip(), "NOT NULL" in rest, " DEFAULT " in f" {rest}" or "GENERATED" in rest)
    return tables


def env_keys(text: str) -> set[str]:
    """The variable names of an `.env` file."""
    return set(re.findall(r"^([A-Za-z_][A-Za-z0-9_]*)=", text, re.MULTILINE))


def product_signals(diff: Diff) -> list[Signal]:
    signals: list[Signal] = []
    if diff.changed(SCHEMA) and (old_text := diff.old(SCHEMA)) is not None:
        old, new = ddl_tables(old_text), ddl_tables(diff.new(SCHEMA) or "")
        for table, columns in sorted(old.items()):
            if table not in new:
                signals.append(Signal("FAIL", "P1", f"{SCHEMA}: table {table} is dropped"))
                continue
            for column, (kind, not_null, _) in sorted(columns.items()):
                after = new[table].get(column)
                if after is None:
                    signals.append(Signal("FAIL", "P1", f"{SCHEMA}: column {table}.{column} is dropped"))
                elif after[0] != kind:
                    signals.append(Signal("FAIL", "P1", f"{SCHEMA}: column {table}.{column} changes type "
                                          f"{kind} -> {after[0]}"))
                elif after[1] and not not_null:
                    signals.append(Signal("FAIL", "P1", f"{SCHEMA}: column {table}.{column} becomes NOT NULL"))
            for column, (_, not_null, filled) in sorted(new[table].items()):
                if column not in columns and not_null and not filled:
                    signals.append(Signal("FAIL", "P1", f"{SCHEMA}: NOT NULL column {table}.{column} without "
                                          "a default is added to an existing table"))
    if diff.changed(CANON) and diff.old(CANON) is not None:
        signals.append(Signal("WARN", "P2", f"{CANON} changes; is an operation, field, parameter or enum value "
                              "removed or renamed, or a request field newly required?"))
    if diff.changed(ENV_EXAMPLE) and (old_env := diff.old(ENV_EXAMPLE)) is not None:
        for gone in sorted(env_keys(old_env) - env_keys(diff.new(ENV_EXAMPLE) or "")):
            signals.append(Signal("WARN", "P3", f"{ENV_EXAMPLE}: variable {gone} goes; do operators set it?"))
    return signals


# --- verdict ---------------------------------------------------------------------------------

def verdict(title: str, body: str, signals: list[Signal]) -> tuple[int, list[str]]:
    lines: list[str] = []
    fails = [s for s in signals if s.level == "FAIL"]
    if MARKED.match(title):
        lines += [f"::notice::{s.ident} {s.text}" for s in signals]
        lines.append("Breaking change: marked with '!'")
        return 0, lines
    waived = bool(WAIVER.search(body))
    for s in signals:
        if s.level == "FAIL" and not waived:
            lines.append(f"::error::{s.ident} {s.text}")
        elif s.level == "FAIL":
            lines.append(f"::notice::{s.ident} {s.text} (the description says 'Not breaking:')")
        else:
            lines.append(f"::warning::{s.ident} {s.text}")
    if fails and not waived:
        lines.append("Fix: a breaking change carries '!' in the pull request title (feat!: #12 ...); if it is "
                     "not breaking for the consumers (core ADR-0074), add a line 'Not breaking: <reason>' to "
                     "the description.")
        return 1, lines
    lines.append("Breaking change: none detected" if not signals else "Breaking change: no failing signal")
    return 0, lines


def repo_kind(config: str, head: str) -> str:
    text = show(head, config)
    if text is None:
        return "product"
    m = KIND.search(text)
    return m.group(1) if m else "product"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--title", required=True, help="pull request title")
    parser.add_argument("--base", required=True, help="the base branch's ref, e.g. origin/develop")
    parser.add_argument("--head", default="HEAD", help="the pull request's head (default HEAD)")
    body = parser.add_mutually_exclusive_group()
    body.add_argument("--body", default=None, help="pull request description")
    body.add_argument("--body-file", default=None, help="file with the pull request description")
    parser.add_argument("--config", default=".factory/factory.yaml", help="AI Factory profile")
    args = parser.parse_args(argv)
    text = args.body or ""
    if args.body_file:
        try:
            with open(args.body_file, encoding="utf-8") as handle:
                text = handle.read()
        except OSError as exc:
            print(f"check_breaking: {exc}", file=sys.stderr)
            return 2
    try:
        diff = Diff(args.base, args.head)
        kind = repo_kind(args.config, args.head)
        signals = core_signals(diff) if kind == "core" else product_signals(diff)
    except subprocess.CalledProcessError as exc:
        print(f"check_breaking: git {' '.join(exc.cmd[1:])} failed: {(exc.stderr or '').strip()}", file=sys.stderr)
        return 2
    except QuotedPath as exc:
        print(f"check_breaking: {exc}", file=sys.stderr)
        return 2
    code, lines = verdict(args.title, text, signals)
    for line in lines:
        print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())
