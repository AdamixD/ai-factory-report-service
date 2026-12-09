"""The product's invariant vectors (tests/vectors/*.json at the product root, ai-factory-core
FR-29) against the registry `app/invariants.py`, through the runner that
`tests/test_vector_runner.py` proves: the format of the managed schema, the parity of files and
entries, and every case on its error code, one test per case.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.invariants import INVARIANTS
from tests.vectors import (
    SCHEMA,
    case_failure,
    describe,
    format_failures,
    load_files,
    load_schema,
    parity_failures,
    runnable_cases,
    stem,
)

FILES = load_files()
SCHEMA_DATA = load_schema()
MISSING = f"{SCHEMA} is missing: restore it with factory init or product sync"
# Cases of the well-formed files that have an entry; the others fail the format and parity test.
CASES = [
    (file, vector_case)
    for file, vector_case in (runnable_cases(FILES, SCHEMA_DATA) if SCHEMA_DATA is not None else [])
    if stem(file) in INVARIANTS
]


def test_the_managed_schema_exists() -> None:
    assert SCHEMA_DATA is not None, MISSING


def test_vector_files_are_well_formed_and_match_the_registry() -> None:
    if SCHEMA_DATA is None:
        pytest.fail(MISSING)
    failures = format_failures(FILES, SCHEMA_DATA) + parity_failures(FILES, INVARIANTS)
    assert [describe(failure) for failure in failures] == []


if CASES:  # no vector files: no case to run, and no empty parametrisation reported as skipped

    @pytest.mark.parametrize(
        ("file", "vector_case"), CASES, ids=[f"{stem(file)}/{case['name']}" for file, case in CASES]
    )
    def test_vector_case(file: str, vector_case: dict[str, Any]) -> None:
        failure = case_failure(file, vector_case, INVARIANTS[stem(file)])
        assert failure is None, describe(failure)
