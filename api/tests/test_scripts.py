"""The package's scripts refuse what they must (spec 195: AC US2/6, US2/7); the gates and the
schema comparison are tested in the managed tests/test_gates.py."""

from __future__ import annotations

import importlib.util
import json
import secrets
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from scripts import baseline_migration, db_checks
from tests.rules.lint import API

SCHEMA = "CREATE TABLE thing (\n    id uuid NOT NULL\n);\nCREATE TYPE kind AS ENUM ('a');\n"


def test_the_baseline_is_a_frozen_copy_of_schema_sql(tmp_path: Path) -> None:
    schema, versions = tmp_path / "schema.sql", tmp_path / "versions"
    versions.mkdir()
    schema.write_text(SCHEMA, encoding="utf-8")
    target = baseline_migration.write_baseline(schema, versions)
    text = target.read_text(encoding="utf-8")
    assert target.name == "0001_baseline.py"
    assert SCHEMA in text
    assert 'op.execute("DROP TYPE IF EXISTS kind CASCADE")' in text
    assert text.index("DROP TYPE IF EXISTS kind") < text.index("DROP TABLE IF EXISTS thing")
    compile(text, str(target), "exec")


def test_a_second_baseline_and_a_missing_schema_are_refused(tmp_path: Path) -> None:
    schema, versions = tmp_path / "schema.sql", tmp_path / "versions"
    versions.mkdir()
    with pytest.raises(baseline_migration.BaselineRefused, match="missing"):
        baseline_migration.write_baseline(schema, versions)
    schema.write_text(SCHEMA, encoding="utf-8")
    (versions / "0001_baseline.py").write_text("", encoding="utf-8")
    with pytest.raises(baseline_migration.BaselineRefused, match="migrations exist"):
        baseline_migration.write_baseline(schema, versions)


USERS = """\
CREATE TABLE app_user (
    app_user_key bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    subject_id varchar(100) NOT NULL,
    user_name varchar(200),
    audit_create_ts timestamp with time zone DEFAULT now() NOT NULL,
    audit_create_by_app_user_key bigint NOT NULL,
    audit_update_ts timestamp with time zone DEFAULT now() NOT NULL,
    audit_update_by_app_user_key bigint NOT NULL,
    CONSTRAINT pk_app_user PRIMARY KEY (app_user_key),
    CONSTRAINT ak1_app_user UNIQUE (subject_id)
);
ALTER TABLE app_user ADD CONSTRAINT fk_app_user_app_user_audit_create_by FOREIGN KEY (audit_create_by_app_user_key) REFERENCES app_user (app_user_key) ON DELETE RESTRICT;
ALTER TABLE app_user ADD CONSTRAINT fk_app_user_app_user_audit_update_by FOREIGN KEY (audit_update_by_app_user_key) REFERENCES app_user (app_user_key) ON DELETE RESTRICT;
"""


def baseline(tmp_path: Path, sql: str, model: dict[str, object] | None = None) -> str:
    schema, versions, package = tmp_path / "schema.sql", tmp_path / "versions", tmp_path / "model.json"
    versions.mkdir()
    schema.write_text(sql, encoding="utf-8")
    if model is not None:
        package.write_text(json.dumps({"format": 1, "model": model}), encoding="utf-8")
    return baseline_migration.write_baseline(schema, versions, package).read_text(encoding="utf-8")


def test_the_baseline_seeds_the_system_user_after_the_schema(tmp_path: Path) -> None:
    written = baseline(tmp_path, USERS)
    seed = (
        "INSERT INTO app_user (app_user_key, subject_id, audit_create_by_app_user_key, "
        "audit_update_by_app_user_key) OVERRIDING SYSTEM VALUE VALUES (1, 'system', 1, 1);\n"
        "SELECT setval(pg_get_serial_sequence('app_user', 'app_user_key'), 1);\n"
    )
    assert seed in written
    assert USERS in written  # SCHEMA stays the frozen copy of schema.sql
    assert written.index("op.execute(SCHEMA)") < written.index("op.execute(SEED)")
    compile(written, "0001_baseline.py", "exec")


def test_the_seed_follows_the_models_prefix_and_user_table(tmp_path: Path) -> None:
    sql = USERS.replace("app_user", "person").replace("audit_", "log_")
    written = baseline(tmp_path, sql, {"audit_prefix": "log", "user_table": "person"})
    assert (
        "INSERT INTO person (person_key, subject_id, log_create_by_person_key, log_update_by_person_key)"
        in written
    )


def test_without_audit_columns_there_is_no_seed(tmp_path: Path) -> None:
    written = baseline(tmp_path, SCHEMA)
    assert "SEED" not in written
    compile(written, "0001_baseline.py", "exec")


def test_a_not_null_user_column_without_a_default_refuses_the_baseline(tmp_path: Path) -> None:
    with pytest.raises(baseline_migration.BaselineRefused, match=r"app_user\.user_name is NOT NULL"):
        baseline(tmp_path, USERS.replace("user_name varchar(200),", "user_name varchar(200) NOT NULL,"))
    assert not list((tmp_path / "versions").iterdir())


def test_a_user_table_without_a_unique_subject_id_refuses_the_baseline(tmp_path: Path) -> None:
    with pytest.raises(baseline_migration.BaselineRefused, match="subject_id under a unique key"):
        baseline(tmp_path, USERS.replace("    CONSTRAINT ak1_app_user UNIQUE (subject_id)\n", ""))


@pytest.mark.db
def test_the_seeded_system_user_references_itself_and_the_next_key_is_2(
    tmp_path: Path, db_engine: Engine
) -> None:
    baseline(tmp_path, USERS)
    spec = importlib.util.spec_from_file_location("baseline", tmp_path / "versions" / "0001_baseline.py")
    assert spec is not None
    assert spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    scratch = f"baseline_{secrets.token_hex(4)}"
    with db_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{scratch}"'))
        connection.execute(text(f'SET LOCAL search_path TO "{scratch}"'))
        connection.exec_driver_sql(migration.SCHEMA)
        connection.exec_driver_sql(migration.SEED)
        connection.exec_driver_sql(
            "INSERT INTO app_user (subject_id, audit_create_by_app_user_key, audit_update_by_app_user_key) VALUES ('subject-a', 1, 1)"
        )
        rows = connection.execute(
            text(
                "SELECT app_user_key, subject_id, audit_create_by_app_user_key, audit_update_by_app_user_key FROM app_user ORDER BY 1"
            )
        ).all()
        connection.execute(text(f'DROP SCHEMA "{scratch}" CASCADE'))
    assert [tuple(row) for row in rows] == [(1, "system", 1, 1), (2, "subject-a", 1, 1)]


def test_without_postgresql_database_tests_fail_with_the_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC US2/7: a missing database fails the run, never skips it (ADR-0055)."""
    monkeypatch.setenv("DB_PORT", "1")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-rE",
            "--tb=short",
            "tests/test_db.py::test_the_database_is_postgresql_16",
        ],
        cwd=API,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0, result.stdout
    assert "docker compose -f api/compose.yaml up -d --wait db" in result.stdout
    assert "skipped" not in result.stdout


class FakeRevision:
    def __init__(self, revision: str, down_revision: str | tuple[str, ...] | None) -> None:
        self.revision, self.down_revision = revision, down_revision


def test_squawk_lints_each_migration_alone_and_skips_a_merge(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC US2/4: Squawk reads each migration's SQL alone; a merge revision does not crash it."""
    history = [  # newest first, as Alembic walks them
        FakeRevision("0004", ("0002", "0003")),
        FakeRevision("0003", "0001"),
        FakeRevision("0002", "0001"),
        FakeRevision("0001", None),
    ]
    steps: list[str] = []

    class Scripts:
        def walk_revisions(self) -> list[FakeRevision]:
            return history

    def upgrade(_config: object, step: str, sql: bool) -> None:
        assert sql
        steps.append(step)
        sys.stdout.write("SELECT 1;\n")  # no CREATE or ALTER: nothing for Squawk to read

    monkeypatch.setattr("alembic.script.ScriptDirectory.from_config", lambda _config: Scripts())
    monkeypatch.setattr("alembic.command.upgrade", upgrade)
    assert db_checks.squawk() == []
    assert steps == ["0001", "0001:0002", "0001:0003"]
