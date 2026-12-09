"""The pytest runner of the invariant vectors (ai-factory-core FR-29, ADR-0016).

It mirrors the web's vitest runner (`src/test/vectors.ts`): it takes the vector files
`tests/vectors/*.json` of the product root and the managed schema as data
(`tests/test_invariants.py` loads them) and returns every failure with its file, case and
expected versus actual. Assertions use the error code, never a message.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from app.core.invariants import Check, Invalid, Valid

ROOT = Path(__file__).resolve().parents[2]
VECTORS = "tests/vectors"
SCHEMA = ".factory/schemas/invariant-vectors.schema.json"
REGISTRY = "app/invariants.py"

type Files = Mapping[str, object]
"""Parsed vector files by their path relative to the product root (`tests/vectors/share.json`)."""


@dataclass(frozen=True)
class Failure:
    file: str
    message: str
    case: str | None = None


@dataclass(frozen=True)
class NotJson:
    """A vector file that is not valid JSON."""

    error: str


def stem(path: str) -> str:
    return Path(path).name.removesuffix(".json")


def load_files(root: Path = ROOT) -> dict[str, object]:
    """Every vector file of the product root; a file that is not JSON is kept as its error text."""
    files: dict[str, object] = {}
    for path in sorted((root / VECTORS).glob("*.json")):
        rel = path.relative_to(root).as_posix()
        try:
            files[rel] = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            files[rel] = NotJson(str(exc))
    return files


def load_schema(root: Path = ROOT) -> dict[str, Any] | None:
    path = root / SCHEMA
    if not path.is_file():
        return None
    schema: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return schema


def format_failures(files: Files, schema: Mapping[str, Any]) -> list[Failure]:
    """Schema errors, a name that differs from the file and duplicate case names."""
    validator = Draft202012Validator(schema)
    failures: list[Failure] = []
    for file, data in files.items():
        if isinstance(data, NotJson):
            failures.append(Failure(file, f"not valid JSON ({data.error})"))
            continue
        errors = sorted(validator.iter_errors(data), key=lambda error: list(error.absolute_path))
        if errors:
            for error in errors:
                pointer = "".join(f"/{part}" for part in error.absolute_path) or "/"
                failures.append(Failure(file, f"{pointer} {error.message} (invariant-vectors.schema.json)"))
            continue
        assert isinstance(data, dict)
        if data["invariant"] != stem(file):
            failures.append(
                Failure(file, f'invariant "{data["invariant"]}" differs from the file name "{stem(file)}"')
            )
        seen: set[str] = set()
        for vector_case in data["cases"]:
            name = vector_case["name"]
            if name in seen:
                failures.append(Failure(file, "the case name appears twice", name))
            seen.add(name)
    return failures


def parity_failures(files: Files, registry: Mapping[str, Check]) -> list[Failure]:
    """A vector file without a registry entry, and an entry without a file."""
    names = {stem(file): file for file in files}
    failures = [
        Failure(file, f'no entry "{name}" in {REGISTRY}')
        for name, file in names.items()
        if name not in registry
    ]
    failures += [
        Failure(
            f"{VECTORS}/{name}.json", f'{REGISTRY} has the entry "{name}" but the vector file does not exist'
        )
        for name in registry
        if name not in names
    ]
    return failures


def case_failure(file: str, vector_case: Mapping[str, Any], check: Check) -> Failure | None:
    """One case against its check: the validity and the error code must both match."""
    expected = "valid" if vector_case["valid"] else f'invalid with "{vector_case["errorCode"]}"'
    try:
        result = check(vector_case["input"])
        match result:
            case Valid():
                actual = "valid"
            case Invalid(error_code):
                actual = f'invalid with "{error_code}"'
            case _:
                actual = f"an unknown result ({result!r})"
    except Exception as exc:  # a raising check is a failure of its case (pyproject: BLE001)
        actual = f"an error ({exc})"
    if actual == expected:
        return None
    return Failure(file, f"expected {expected}, got {actual}", vector_case["name"])


def runnable_cases(files: Files, schema: Mapping[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """`(file, case)` of every well-formed file: a malformed file's cases never run."""
    broken = {failure.file for failure in format_failures(files, schema)}
    cases: list[tuple[str, dict[str, Any]]] = []
    for file, data in files.items():
        if file in broken or not isinstance(data, dict):
            continue
        cases += [(file, vector_case) for vector_case in data["cases"]]
    return cases


def vector_failures(files: Files, schema: Mapping[str, Any], registry: Mapping[str, Check]) -> list[Failure]:
    """Every failure of the vectors against the registry: format, parity and each case."""
    failures = format_failures(files, schema) + parity_failures(files, registry)
    for file, vector_case in runnable_cases(files, schema):
        check = registry.get(stem(file))
        if check is None:
            continue
        failure = case_failure(file, vector_case, check)
        if failure is not None:
            failures.append(failure)
    return failures


def describe(failure: Failure) -> str:
    name = "" if failure.case is None else f' \N{EN DASH} case "{failure.case}"'
    return f"{failure.file}{name}: {failure.message}"
