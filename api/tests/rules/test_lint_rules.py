"""Rules enforced by ruff: each invalid fixture is caught, each valid one is clean."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.rules.lint import API, fixture, pyproject, ruff_codes

CASES = {
    # rule: the ruff codes that catch its invalid fixture
    "GR-ERR-001": {"S110", "BLE001"},
    "GR-ERR-002": {"B904"},
    "GR-LOG-002": {"T201"},
    "GR-SEC-001": {"TID251"},
    "GR-AUTH-001": {"TID251"},
    "GR-AUTH-003": {"TID251"},
    "ADR-0052": {"TID251"},
    "ADR-0055": {"TID251"},
}


def check(rule: str) -> None:
    caught = ruff_codes(fixture(rule, "invalid"))
    assert CASES[rule] <= caught, f"{rule}: expected {sorted(CASES[rule])}, ruff reported {sorted(caught)}"
    clean = ruff_codes(fixture(rule, "valid")) & CASES[rule]
    assert not clean, f"{rule}: the valid fixture is reported: {sorted(clean)}"


def test_GR_ERR_001_empty_except_is_caught_even_with_noqa() -> None:
    check("GR-ERR-001")


def test_GR_ERR_002_raise_in_except_keeps_the_cause() -> None:
    check("GR-ERR-002")


def test_GR_LOG_002_print_is_caught() -> None:
    check("GR-LOG-002")


def test_GR_SEC_001_environment_is_read_only_by_settings() -> None:
    check("GR-SEC-001")
    ignores = pyproject()["tool"]["ruff"]["lint"]["per-file-ignores"]  # type: ignore[index]
    allowed = sorted(path for path, codes in ignores.items() if "TID251" in codes)
    assert allowed == ["app/core/settings.py"], allowed


def test_GR_AUTH_001_requests_and_urllib_are_banned() -> None:
    check("GR-AUTH-001")


def test_GR_AUTH_003_inbound_basic_and_api_keys_are_banned() -> None:
    check("GR-AUTH-003")


def test_ADR_0052_sqlmodel_and_asyncer_are_banned() -> None:
    check("ADR-0052")


def test_ADR_0055_no_sqlite() -> None:
    check("ADR-0055")


def test_ruff_has_no_second_configuration() -> None:
    """The effective configuration is pyproject.toml; a ruff.toml would override it."""
    assert not [p.name for p in (API / "ruff.toml", API / ".ruff.toml") if p.exists()]


@pytest.mark.parametrize("path", sorted((API / "app").rglob("*.py")), ids=lambda p: str(p.relative_to(API)))
def test_ADR_0055_no_sqlite_url_in_the_application(path: Path) -> None:
    assert "sqlite" not in path.read_text(encoding="utf-8").lower()
