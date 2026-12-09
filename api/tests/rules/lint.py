"""Helpers: run the project's effective ruff and import-linter configuration on fixtures."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

API = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def pyproject() -> dict[str, object]:
    with (API / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)


def ruff_codes(path: Path) -> set[str]:
    """Rule codes ruff reports for `path` with CI's flags (`--ignore-noqa`)."""
    ruff = shutil.which("ruff") or str(Path(sys.executable).parent / "ruff")
    result = subprocess.run(
        [ruff, "check", "--ignore-noqa", "--no-cache", "--output-format", "json", "--exit-zero", str(path)],
        cwd=API,
        capture_output=True,
        text=True,
        check=True,
    )
    return {item["code"] for item in json.loads(result.stdout)}


def fixture(rule: str, variant: str) -> Path:
    return FIXTURES / rule / f"{variant}.py"
