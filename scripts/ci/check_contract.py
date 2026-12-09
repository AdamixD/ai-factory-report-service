#!/usr/bin/env python3
"""Check that `contracts/openapi.yaml` is the only API canon (CI `Contract`, NFR-09, ADR-0024).

An OpenAPI document is a tracked or unignored `.yaml`, `.yml` or `.json` file with a
top-level `openapi` key. Source materials (`docs/sources/**`) are evidence and are
never treated as the product's API.

Errors:
1. an OpenAPI document lies outside `contracts/openapi.yaml` and
   `specs/<feature>/contracts/`;
2. with `--base <ref>` (pull requests): an OpenAPI draft under
   `specs/<feature>/contracts/` was added, changed or deleted between `<ref>` and
   HEAD, but `contracts/openapi.yaml` was not changed;
3. `contracts/openapi.yaml` has a `$ref` to `http://` or `https://` (the contract is
   self-contained, and the validator would reach the network);
4. `contracts/openapi.yaml` fails structural validation by the pinned validator
   (`openapi-spec-validator`, run through `uvx`; `AF_OPENAPI_VALIDATOR` overrides
   the command for tests);
5. with `--base <ref>`: a file under `contracts/` changed between `<ref>` and HEAD, but no
   spec directory added by the branch names it in its `spec.md` – the canon changes only with
   its feature's spec (canon check, ADR-0050);
6. a schema of `contracts/openapi.yaml` with `format: decimal` is not `type: string` with a
   `pattern` (GR-API-001, ADR-0051);
7. a mapping key (a property), a parameter `name:` or a path variable of `contracts/openapi.yaml`
   is the name of a surrogate-key column of `docs/generated/data-model/model.json`, in snake or
   lower camel case – the API identifies a resource by its public identifier (GR-DATA-013,
   ADR-0068); without `model.json` the rule is skipped.

OpenAPI documents built at test time in a temporary directory (the golden slice of the stack
package `fastapi`, gate tests) are not files of the repository and are not checked.

Exit code 0 = ok, 1 = errors. Standard library only; the validator runs through uvx.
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
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import process_rules  # noqa: E402  (paths from git: core.quotepath=off, #203 E-3)

CANON = "contracts/openapi.yaml"
VALIDATOR = "uvx --from openapi-spec-validator==0.9.0 openapi-spec-validator"
SUFFIXES = (".yaml", ".yml", ".json")
EXCLUDED = ("docs/sources/",)
YAML_KEY = re.compile(r"^[\"']?openapi[\"']?\s*:", re.MULTILINE)
REMOTE_REF = re.compile(r"[\"']?\$ref[\"']?\s*:\s*[\"']?https?://", re.IGNORECASE)


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def is_openapi(text: str, suffix: str) -> bool:
    if suffix == ".json":
        try:
            data = json.loads(text)
        except ValueError:
            return False
        return isinstance(data, dict) and "openapi" in data
    return bool(YAML_KEY.search(text))


def is_draft(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return len(parts) >= 4 and parts[0] == "specs" and parts[2] == "contracts"


def candidates(paths: list[str]) -> list[str]:
    return [p for p in paths if p.endswith(SUFFIXES) and not p.startswith(EXCLUDED)]


def documents(root: Path) -> tuple[list[str], list[str]]:
    """OpenAPI documents in the working tree (tracked and unignored), and errors."""
    try:
        listed = process_rules.git_paths("ls-files", "--cached", "--others", "--exclude-standard", cwd=root)
    except subprocess.CalledProcessError as error:
        return [], [f"git ls-files failed: {error.stderr.strip()}"]
    except process_rules.QuotedPath as error:
        return [], [str(error)]
    found = []
    for rel in candidates(sorted(set(listed))):
        path = root / rel
        if path.is_file() and is_openapi(path.read_text(encoding="utf-8", errors="replace"), path.suffix):
            found.append(rel)
    return found, []


def check_location(docs: list[str]) -> list[str]:
    return [
        f"{rel}: an OpenAPI document outside {CANON} and specs/<feature>/contracts/ – move it into the canon (core NFR-09)"
        for rel in docs
        if rel != CANON and not is_draft(rel)
    ]


def changes(root: Path, base: str) -> tuple[list[tuple[str, str]], list[str]]:
    """(status, path) of every path changed in base...HEAD, or the error."""
    try:
        return process_rules.git_status_paths("diff", "--name-status", "--no-renames", f"{base}...HEAD", cwd=root), []
    except subprocess.CalledProcessError as error:
        return [], [f"git diff {base}...HEAD failed: {error.stderr.strip()}"]
    except process_rules.QuotedPath as error:
        return [], [str(error)]


def check_canon_updated(root: Path, base: str) -> list[str]:
    pairs, errors = changes(root, base)
    if errors:
        return errors
    changed = {path: status for status, path in pairs}
    drafts = []
    for path in candidates(sorted(changed)):
        if not is_draft(path):
            continue
        if changed[path] == "D":
            old = git(root, "show", f"{base}:{path}")
            text = old.stdout if old.returncode == 0 else ""
        else:
            file = root / path
            text = file.read_text(encoding="utf-8", errors="replace") if file.is_file() else ""
        if is_openapi(text, PurePosixPath(path).suffix):
            drafts.append(path)
    if drafts and CANON not in changed:
        return [
            f"{path}: this OpenAPI draft changed but {CANON} did not – update the canon in the same pull request (core NFR-09)"
            for path in drafts
        ]
    return []


def check_canon(root: Path) -> list[str]:
    path = root / CANON
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    errors = [
        f"{CANON}:{number}: $ref to a remote document – keep the contract self-contained"
        for number, line in enumerate(text.splitlines(), 1)
        if REMOTE_REF.search(line)
    ]
    if errors:
        return errors
    command = shlex.split(os.environ.get("AF_OPENAPI_VALIDATOR", VALIDATOR))
    if shutil.which(command[0]) is None:
        return [f"{command[0]} not found – install uv (https://docs.astral.sh/uv/) to validate {CANON}"]
    result = subprocess.run([*command, CANON], cwd=root, capture_output=True, text=True)
    if result.returncode != 0:
        output = [line.strip() for line in (result.stdout + result.stderr).splitlines() if line.strip()]
        reason = next((line for line in output if "Error" in line), output[0] if output else f"exit {result.returncode}")
        return [f"{CANON}: not a valid OpenAPI document ({reason}); run: {' '.join(command)} {CANON}"]
    return []


def check_canon_has_spec(root: Path, base: str) -> list[str]:
    """Rule 5 (ADR-0050): a change under contracts/ is named by a spec this branch adds."""
    pairs, errors = changes(root, base)
    if errors:
        return errors
    contracts = sorted(p for _, p in pairs if p.startswith("contracts/"))
    if not contracts:
        return []
    added = sorted({
        "/".join(PurePosixPath(p).parts[:2])
        for status, p in pairs
        if status == "A" and p.startswith("specs/") and p.endswith("/spec.md")
    })
    texts = "\n".join((root / spec / "spec.md").read_text(encoding="utf-8", errors="replace") for spec in added)
    missing = [p for p in contracts if p not in texts]
    if not missing:
        return []
    where = f"the spec.md of {', '.join(added)}" if added else "a spec directory added by this pull request"
    return [
        f"{path}: changed without its feature's spec – name it in {where}; when a contract gate fails, "
        "fix the code, not the canon (canon check, ADR-0050)"
        for path in missing
    ]


DECIMAL = re.compile(r"^(\s*)(?:-\s+)?format:\s*['\"]?decimal['\"]?\s*$")
FLOW_DECIMAL = re.compile(r"\{[^{}]*\bformat:\s*['\"]?decimal['\"]?[^{}]*\}")


def string_type(value: str) -> bool:
    value = value.strip().strip("'\"")
    return value == "string" or re.fullmatch(r"\[\s*['\"]?string['\"]?\s*,\s*['\"]?null['\"]?\s*\]", value) is not None


def check_decimals(root: Path) -> list[str]:
    """Rule 6 (GR-API-001, ADR-0051): `format: decimal` only on a string with a pattern."""
    path = root / CANON
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    errors = []
    for number, line in enumerate(lines, 1):
        for flow in FLOW_DECIMAL.findall(line):
            fields = dict(
                (k.strip(), v.strip()) for k, _, v in (part.partition(":") for part in flow.strip("{}").split(","))
            )
            if not string_type(fields.get("type", "")) or "pattern" not in fields:
                errors.append(number)
        match = DECIMAL.match(line)
        if not match:
            continue
        indent = line.index("format")
        siblings: dict[str, str] = {}
        for step in (-1, 1):
            index = number - 1 + step
            while 0 <= index < len(lines):
                other = lines[index]
                if other.strip() and not other.lstrip().startswith("#"):
                    level = len(other) - len(other.lstrip(" -"))
                    if level < indent:
                        break
                    if level == indent and ":" in other:
                        key, _, value = other.strip().lstrip("- ").partition(":")
                        siblings[key.strip()] = value
                index += step
        if not string_type(siblings.get("type", "")) or "pattern" not in siblings:
            errors.append(number)
    return [
        f"{CANON}:{number}: a decimal must be `type: string` with a `pattern` (GR-API-001, ADR-0051)"
        for number in errors
    ]


MODEL_JSON = "docs/generated/data-model/model.json"
MAPPING_KEY = re.compile(r"^\s*(?:-\s+)?['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?\s*:")
PARAMETER_NAME = re.compile(r"^\s*(?:-\s+)?name:\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?\s*$")
PATH_VARIABLE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def camel(snake: str) -> str:
    head, *rest = snake.split("_")
    return head + "".join(word[:1].upper() + word[1:] for word in rest)


def check_surrogate_keys(root: Path) -> list[str]:
    """Rule 7 (GR-DATA-013, ADR-0068): no surrogate-key column name in the contract."""
    path, model = root / CANON, root / MODEL_JSON
    if not path.is_file() or not model.is_file():
        return []
    try:
        columns = json.loads(model.read_text(encoding="utf-8")).get("surrogate_key_columns", [])
    except ValueError as exc:
        return [f"{MODEL_JSON}: not JSON ({exc}); regenerate it with python3 scripts/data_model_package.py"]
    names = {form: column for column in columns for form in (column, camel(column))}
    errors = []
    for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        found = [m.group(1) for m in (MAPPING_KEY.match(line), PARAMETER_NAME.match(line)) if m]
        found += PATH_VARIABLE.findall(line)
        for name in dict.fromkeys(found):
            if name in names:
                errors.append(f"{CANON}:{number}: GR-DATA-013 {name} is the surrogate key column {names[name]}; "
                              "identify the resource by its public identifier (ADR-0068)")
    return errors


def check(root: Path, base: str | None) -> list[str]:
    docs, errors = documents(root)
    errors += check_location(docs)
    if base:
        errors += check_canon_updated(root, base)
        errors += check_canon_has_spec(root, base)
    errors += check_decimals(root)
    errors += check_surrogate_keys(root)
    errors += check_canon(root)
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", nargs="?", type=Path, default=Path("."), help="repository root (default: .)")
    parser.add_argument("--base", help="base ref of the pull request (e.g. origin/develop); omit on pushes")
    args = parser.parse_args(argv)
    errors = check(args.root.resolve(), args.base)
    print(f"[{'FAIL' if errors else 'ok'}] Contract")
    for error in errors:
        print(f"  - {error}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
