"""GR-SEC-001 and GR-SEC-002 in the backend (gitleaks and check_env_files.py run in common CI)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from pydantic import SecretStr

from app.core.settings import Settings
from tests.rules.lint import API


def ignored(tmp_path: Path, name: str) -> bool:
    """Whether api/.gitignore ignores `name` (checked in a scratch repository, so it works before git init)."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    shutil.copy(API / ".gitignore", tmp_path / ".gitignore")
    result = subprocess.run(["git", "check-ignore", "--no-index", "-q", name], cwd=tmp_path, check=False)
    assert result.returncode in {0, 1}, result
    return result.returncode == 0


@pytest.mark.parametrize("name", [".env", ".env.local", ".env.production"])
def test_GR_SEC_002_env_files_are_ignored(tmp_path: Path, name: str) -> None:
    assert ignored(tmp_path, name), f"{name} is not git-ignored in api/"


def test_GR_SEC_002_env_example_is_committed(tmp_path: Path) -> None:
    assert not ignored(tmp_path, ".env.example")
    assert (API / ".env.example").is_file()


def test_GR_SEC_001_secret_settings_are_secret_str() -> None:
    secret_words = ("password", "secret", "token", "key")
    for name, field in Settings.model_fields.items():
        if any(word in name for word in secret_words):
            assert field.annotation is SecretStr, f"Settings.{name} must be SecretStr"


def test_GR_SEC_001_a_secret_never_shows_in_repr() -> None:
    settings = Settings(db_password=SecretStr("hunter2"))
    assert "hunter2" not in repr(settings)
    assert "hunter2" not in str(settings.model_dump())
