"""The runner proves itself on fixtures (ai-factory-core FR-29, like the web's
`src/test/vectors.test.ts`): it fails on a wrong validity, a wrong error code, a malformed file, a
message instead of a code and a parity break, and passes on a correct file and on no files.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter

from app.core.decimals import Percent3
from app.core.invariants import Check, Invalid, Valid, pydantic_check
from tests.vectors import SCHEMA, Files, NotJson, describe, load_files, load_schema, vector_failures

CODES = {"decimal_string_pattern": "share-format", "decimal_string_type": "share-type"}
REGISTRY: dict[str, Check] = {"share": pydantic_check(TypeAdapter(Percent3), CODES)}

VALID = {"name": "three decimals", "input": "12.345", "valid": True}
TOO_PRECISE = {"name": "four decimals", "input": "12.3456", "valid": False, "errorCode": "share-format"}
NUMBER = {"name": "a JSON number", "input": 12.5, "valid": False, "errorCode": "share-type"}
FILE = "tests/vectors/share.json"

type Run = Callable[..., list[str]]


def share(*cases: dict[str, Any]) -> dict[str, Any]:
    return {"invariant": "share", "rules": ["BR-01"], "cases": list(cases)}


@pytest.fixture(scope="module")
def schema() -> dict[str, Any]:
    loaded = load_schema()
    if loaded is None:
        pytest.fail(f"{SCHEMA} is missing: restore it with factory init or product sync")
    return loaded


@pytest.fixture
def failures(schema: dict[str, Any]) -> Run:
    def run(files: Files, registry: dict[str, Check] = REGISTRY) -> list[str]:
        return [describe(failure) for failure in vector_failures(files, schema, registry)]

    return run


def test_pydantic_check_maps_the_error_type_to_the_code() -> None:
    check = REGISTRY["share"]
    assert check("100") == Valid()
    assert check("12.3456") == Invalid("share-format")
    assert check(12.5) == Invalid("share-type")


def test_pydantic_check_raises_on_an_unmapped_error_type() -> None:
    with pytest.raises(LookupError, match="decimal_string_pattern"):
        pydantic_check(TypeAdapter(Percent3), {})("12.3456")


def test_passes_a_correct_file(failures: Run) -> None:
    assert failures({FILE: share(VALID, TOO_PRECISE, NUMBER)}) == []


def test_passes_with_no_vector_files_and_an_empty_registry(failures: Run) -> None:
    assert failures({}, {}) == []


def test_fails_on_a_wrong_validity(failures: Run) -> None:
    assert failures({FILE: share(VALID | {"input": "100.5"}, TOO_PRECISE)}) == [
        'tests/vectors/share.json \N{EN DASH} case "three decimals": expected valid, got invalid with "share-format"'
    ]


def test_fails_on_a_wrong_error_code(failures: Run) -> None:
    assert failures({FILE: share(VALID, NUMBER | {"errorCode": "share-format"})}) == [
        'tests/vectors/share.json \N{EN DASH} case "a JSON number": expected invalid with "share-format", '
        'got invalid with "share-type"'
    ]


def test_fails_on_a_malformed_file_and_does_not_run_its_cases(failures: Run) -> None:
    result = failures({FILE: {"invariant": "share", "cases": [VALID | {"input": "100.5"}, TOO_PRECISE]}})
    assert (
        "tests/vectors/share.json: / 'rules' is a required property (invariant-vectors.schema.json)" in result
    )
    assert not any(", got " in line for line in result)  # no case ran


def test_fails_on_a_file_that_is_not_json(failures: Run, tmp_path: Path) -> None:
    (tmp_path / "tests/vectors").mkdir(parents=True)
    (tmp_path / "tests/vectors/share.json").write_text("{", encoding="utf-8")
    files = load_files(tmp_path)
    assert isinstance(files[FILE], NotJson)
    assert failures(files)[0].startswith("tests/vectors/share.json: not valid JSON")


def test_fails_on_an_error_code_on_a_valid_case(failures: Run) -> None:
    result = failures({FILE: share(VALID | {"errorCode": "share-format"}, TOO_PRECISE)})
    assert any(line.startswith("tests/vectors/share.json: /cases/0 ") for line in result), result
    assert not any(", got " in line for line in result)  # no case ran


def test_fails_on_a_message_instead_of_a_code(failures: Run) -> None:
    message_only = {"name": "four decimals", "input": "12.3456", "valid": False, "message": "Too precise"}
    result = failures({FILE: share(VALID, message_only)})
    assert any(line.startswith("tests/vectors/share.json: /cases/1 ") for line in result), result
    assert any("'errorCode' is a required property" in line for line in result), result
    assert not any(", got " in line for line in result)  # no case ran


def test_fails_on_a_file_name_that_differs_from_the_invariant_and_a_duplicate_case(failures: Run) -> None:
    files = {"tests/vectors/share-range.json": share(VALID, TOO_PRECISE, TOO_PRECISE)}
    assert failures(files, {"share-range": REGISTRY["share"]}) == [
        'tests/vectors/share-range.json: invariant "share" differs from the file name "share-range"',
        'tests/vectors/share-range.json \N{EN DASH} case "four decimals": the case name appears twice',
    ]


def test_fails_on_a_file_without_an_entry_and_an_entry_without_a_file(failures: Run) -> None:
    assert failures({FILE: share(VALID, TOO_PRECISE)}, {"limit": REGISTRY["share"]}) == [
        'tests/vectors/share.json: no entry "share" in app/invariants.py',
        'tests/vectors/limit.json: app/invariants.py has the entry "limit" but the vector file does not exist',
    ]


def test_fails_when_a_check_returns_an_unknown_result(failures: Run) -> None:
    def odd(_value: object) -> Any:  # a check outside the CheckResult union
        return "valid"

    result = failures({FILE: share(VALID, TOO_PRECISE)}, {"share": odd})
    assert result == [
        'tests/vectors/share.json \N{EN DASH} case "three decimals": expected valid, '
        "got an unknown result ('valid')",
        'tests/vectors/share.json \N{EN DASH} case "four decimals": expected invalid with "share-format", '
        "got an unknown result ('valid')",
    ]


def test_fails_when_a_check_raises(failures: Run) -> None:
    unmapped = {"share": pydantic_check(TypeAdapter(Percent3), {})}
    result = failures({FILE: share(VALID, TOO_PRECISE)}, unmapped)
    assert len(result) == 1
    assert result[0].startswith(
        'tests/vectors/share.json \N{EN DASH} case "four decimals": expected invalid with "share-format", '
        "got an error (No error code for the Pydantic error type 'decimal_string_pattern'"
    )
