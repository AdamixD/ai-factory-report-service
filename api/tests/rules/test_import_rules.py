"""Rules enforced by import-linter, run on a throwaway package with the project's contracts."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from tests.rules.lint import API

LINT_IMPORTS = shutil.which("lint-imports") or str(Path(sys.executable).parent / "lint-imports")


def lint(tmp_path: Path, files: dict[str, str]) -> subprocess.CompletedProcess[str]:
    shutil.copy(API / "pyproject.toml", tmp_path / "pyproject.toml")
    for name, body in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    for package in {p.parent for p in tmp_path.rglob("*.py")}:
        (package / "__init__.py").touch()
    return subprocess.run(
        [LINT_IMPORTS, "--no-cache"], cwd=tmp_path, capture_output=True, text=True, check=False
    )


BASE = {
    "app/core/upstream.py": "import httpx2\n",
    "app/core/db.py": "import sqlalchemy\nimport pg8000\n",
    "app/items/router.py": "from app.items import service\n",
    "app/items/service.py": "from app.items import repository\n",
    "app/items/repository.py": "from app.core import db\n",
    "app/items/models.py": "from app.core import db\n",
    "app/invariants.py": "\n",  # the registry, empty as in the template
}


def test_valid_layout_passes(tmp_path: Path) -> None:
    result = lint(tmp_path, BASE)
    assert result.returncode == 0, result.stdout


def test_GR_AUTH_001_httpx_outside_the_factory_fails(tmp_path: Path) -> None:
    result = lint(
        tmp_path, BASE | {"app/items/service.py": "import httpx2\nfrom app.items import repository\n"}
    )
    assert result.returncode != 0
    assert "GR-AUTH-001" in result.stdout, result.stdout


def test_GR_AUTH_001_httpx_in_integrations_passes(tmp_path: Path) -> None:
    result = lint(tmp_path, BASE | {"app/integrations/catalog/client.py": "import httpx2\n"})
    assert result.returncode == 0, result.stdout


def test_router_importing_the_database_fails(tmp_path: Path) -> None:
    result = lint(tmp_path, BASE | {"app/items/router.py": "from app.items import repository\n"})
    assert result.returncode != 0
    assert "Routers never touch the database" in result.stdout, result.stdout


def test_repository_importing_the_service_fails(tmp_path: Path) -> None:
    result = lint(tmp_path, BASE | {"app/items/repository.py": "from app.items import service\n"})
    assert result.returncode != 0
    assert "Domain layers" in result.stdout, result.stdout


def test_driver_outside_core_db_fails(tmp_path: Path) -> None:
    result = lint(tmp_path, BASE | {"app/items/repository.py": "import pg8000\n"})
    assert result.returncode != 0
    assert "database driver" in result.stdout, result.stdout


def test_invariant_registry_importing_a_service_fails(tmp_path: Path) -> None:
    result = lint(tmp_path, BASE | {"app/invariants.py": "from app.items import service\n"})
    assert result.returncode != 0
    assert "invariant registry" in result.stdout, result.stdout


def test_invariant_registry_importing_a_schema_passes(tmp_path: Path) -> None:
    files = BASE | {
        "app/items/schemas.py": "import decimal\n",
        "app/invariants.py": "from app.items import schemas\n",
    }
    result = lint(tmp_path, files)
    assert result.returncode == 0, result.stdout
