#!/usr/bin/env python3
"""Check the invariant vectors `tests/vectors/*.json` (CI step of `Contract`, FR-29, ADR-0016, ADR-0047).

A vector file holds one invariant's cases in the format of
`.factory/schemas/invariant-vectors.schema.json` (a managed copy of the core schema). This
check is the language-independent half: every stack's runner validates the same files and
runs their cases.

Errors, each naming the file:
1. the file is not valid JSON;
2. the file breaks the schema (the pinned validator `check-jsonschema`, run through `uvx`
   only when vector files exist; `AF_JSONSCHEMA_VALIDATOR` overrides the command for tests);
3. `invariant` differs from the file name without `.json`;
4. two cases have the same `name`;
5. a `rules` ID is not defined: `BR-NN` as a row of `docs/domain-model.md`, `FR-NN` as a row
   of `docs/requirements/requirements.md` whose status is not `deprecated`;
6. with `contracts/openapi.yaml` (from P3): an `x-invariants` value that is not a flow list of
   kebab-case names on one line (`x-invariants: [share, share-limit]`), a name without a
   vector file, or a vector file that no `x-invariants` names.

No vector files and no `x-invariants`: passes ("no vectors"). Exit code 0 = ok, 1 = errors.
Standard library only; the validator runs through uvx.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

VECTORS = "tests/vectors"
SCHEMA = ".factory/schemas/invariant-vectors.schema.json"
CONTRACT = "contracts/openapi.yaml"
DOMAIN_MODEL = "docs/domain-model.md"
REGISTER = "docs/requirements/requirements.md"
VALIDATOR = "uvx --from check-jsonschema==0.39.0 check-jsonschema"
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
X_INVARIANTS = re.compile(r"""^\s*(?:-\s+)?["']?x-invariants["']?\s*:(.*)$""")
FLOW_LIST = re.compile(r"^\[(.*)\]$")
BR_ROW = re.compile(r"^\|\s*(BR-\d{2,})\s*\|", re.MULTILINE)
FR_ROW = re.compile(r"^\|\s*(FR-\d{2,})\s*\|.*\|\s*([^|]*?)\s*\|\s*$", re.MULTILINE)


def vector_paths(root: Path) -> list[str]:
    return [path.relative_to(root).as_posix() for path in sorted((root / VECTORS).glob("*.json"))]


def load(root: Path, rels: list[str]) -> tuple[dict[str, object], list[str]]:
    """Parsed vector files by relative path (any JSON value; the schema checks the shape), and parse errors."""
    files: dict[str, object] = {}
    errors: list[str] = []
    for rel in rels:
        path = root / rel
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            errors.append(f"{rel}: not valid JSON ({e})")
            continue
        files[rel] = data
    return files, errors


def check_schema(root: Path, rels: list[str]) -> list[str]:
    if not rels:
        return []
    if not (root / SCHEMA).is_file():
        return [f"{SCHEMA} is missing – it is a managed file of ai-factory-core; restore it with factory init or product sync"]
    command = shlex.split(os.environ.get("AF_JSONSCHEMA_VALIDATOR", VALIDATOR))
    if shutil.which(command[0]) is None:
        return [f"{command[0]} not found – install uv (https://docs.astral.sh/uv/) to validate {VECTORS}/"]
    result = subprocess.run([*command, "--schemafile", SCHEMA, *rels], cwd=root, capture_output=True, text=True)
    if result.returncode == 0:
        return []
    lines = [line.strip() for line in (result.stdout + result.stderr).splitlines() if "::" in line]
    if not lines:
        output = (result.stdout + result.stderr).strip().splitlines()
        lines = [f"schema validation failed ({output[-1] if output else f'exit {result.returncode}'})"]
    return [line.replace("::", ": ", 1) + f" ({SCHEMA})" for line in lines]


def check_files(files: dict[str, object]) -> list[str]:
    errors = []
    for rel, data in files.items():
        if not isinstance(data, dict):
            continue  # the schema reports it
        stem = Path(rel).stem
        if isinstance(data.get("invariant"), str) and data["invariant"] != stem:
            errors.append(f"{rel}: invariant {data['invariant']!r} differs from the file name {stem!r}")
        seen: set[str] = set()
        for case in data.get("cases") or []:
            name = case.get("name") if isinstance(case, dict) else None
            if isinstance(name, str):
                if name in seen:
                    errors.append(f"{rel}: case name {name!r} appears twice – case names are unique in a file")
                seen.add(name)
    return errors


def defined_rules(root: Path) -> set[str]:
    ids: set[str] = set()
    model = root / DOMAIN_MODEL
    if model.is_file():
        ids.update(BR_ROW.findall(model.read_text(encoding="utf-8")))
    register = root / REGISTER
    if register.is_file():
        for fr, status in FR_ROW.findall(register.read_text(encoding="utf-8")):
            if not status.startswith("deprecated"):
                ids.add(fr)
    return ids


def check_rules(root: Path, files: dict[str, object]) -> list[str]:
    defined = defined_rules(root)
    errors = []
    for rel, data in files.items():
        rules = data.get("rules") if isinstance(data, dict) else None
        for rule in rules if isinstance(rules, list) else []:
            if not isinstance(rule, str) or rule in defined:
                continue
            where = DOMAIN_MODEL if rule.startswith("BR-") else f"{REGISTER} (or deprecated there)"
            errors.append(f"{rel}: rule {rule} is not defined in {where}")
    return errors


def contract_names(root: Path) -> tuple[set[str], list[str], bool]:
    """Invariant names of the contract's `x-invariants`, errors, and whether a contract exists."""
    path = root / CONTRACT
    if not path.is_file():
        return set(), [], False
    names: set[str] = set()
    errors = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        match = X_INVARIANTS.match(line)
        if not match:
            continue
        value = match.group(1).split(" #", 1)[0].strip()
        flow = FLOW_LIST.match(value)
        items = [item.strip().strip("\"'") for item in flow.group(1).split(",")] if flow else []
        if not flow or not items or not all(KEBAB.match(item) for item in items):
            errors.append(f"{CONTRACT}:{number}: write x-invariants as a flow list of kebab-case invariant names on one line, e.g. x-invariants: [share]")
            continue
        names.update(items)
    return names, errors, True


def check_contract(root: Path, rels: list[str]) -> list[str]:
    names, errors, exists = contract_names(root)
    if not exists:
        return []
    stems = {Path(rel).stem for rel in rels}
    for name in sorted(names - stems):
        errors.append(f"{CONTRACT}: x-invariants names {name!r} but {VECTORS}/{name}.json does not exist")
    for rel in rels:
        if Path(rel).stem not in names:
            errors.append(f"{rel}: no x-invariants in {CONTRACT} names {Path(rel).stem!r} – mark the schema or property that enforces it (af-derive-model)")
    return errors


def check(root: Path) -> tuple[list[str], int]:
    """Errors, and the number of vector files."""
    rels = vector_paths(root)
    files, errors = load(root, rels)
    errors += check_schema(root, sorted(files))
    errors += check_files(files)
    errors += check_rules(root, files)
    errors += check_contract(root, rels)
    return errors, len(rels)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", nargs="?", type=Path, default=Path("."), help="repository root (default: .)")
    args = parser.parse_args(argv)
    errors, count = check(args.root.resolve())
    note = "" if errors else (" (no vectors)" if count == 0 else f" ({count} vector files)")
    print(f"[{'FAIL' if errors else 'ok'}] Vectors{note}")
    for error in errors:
        print(f"  - {error}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
