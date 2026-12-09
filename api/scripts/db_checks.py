"""Database checks of the `db` job (ADR-0039, ADR-0055), on the PostgreSQL of `compose.yaml`.

1. Alembic has at most one head.
2. Like `alembic check`: the models equal the migrated schema (on a throwaway database),
   apart from comments, which come from docs/data-model.md.
3. Squawk lints the SQL of each migration (`alembic upgrade <previous>:<revision> --sql`).
4. `scripts/schema_compare.py`: the migrations produce `docs/generated/schema.sql`.

Usage: uv run python -m scripts.db_checks   (exit 0 = all passed)
"""

from __future__ import annotations

import io
import secrets
import shutil
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from app.core.db import Base, database_url
from app.core.settings import get_settings
from scripts.schema_compare import model_tables

# Comments come from docs/data-model.md through schema.sql; models do not repeat them.
COMMENT_OPS = {"add_table_comment", "remove_table_comment", "modify_comment"}
# alembic_version's varchar is Alembic's own; product columns are text with checks (ADR-0038).
SQUAWK_EXCLUDED = "prefer-text-field"

API = Path(__file__).resolve().parents[1]
BIN = Path(sys.executable).parent


def config(url: object | None = None) -> Config:
    result = Config(str(API / "alembic.ini"))
    if url is not None:
        result.attributes["url"] = url
    return result


def one_head() -> list[str]:
    heads = ScriptDirectory.from_config(config()).get_heads()
    return (
        []
        if len(heads) <= 1
        else [f"Alembic has {len(heads)} heads ({', '.join(heads)}); merge them into one"]
    )


def models_match_migrations() -> list[str]:
    admin = create_engine(database_url(get_settings(), "postgres"), isolation_level="AUTOCOMMIT")
    name = f"check_{secrets.token_hex(4)}"
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        url = database_url(get_settings(), name)
        command.upgrade(config(url), "head")
        model_tables()
        engine = create_engine(url)
        try:
            with engine.connect() as connection:
                context = MigrationContext.configure(connection, opts={"compare_type": True})
                diffs = [
                    d for d in compare_metadata(context, Base.metadata) if operation(d) not in COMMENT_OPS
                ]
        finally:
            engine.dispose()
        if diffs:
            return [f"alembic check: the models differ from the migrations: {diffs}"]
        return []
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def operation(diff: object) -> str:
    """The operation name of an autogenerate difference (a tuple, or a list of tuples)."""
    first = diff[0] if isinstance(diff, list) and diff else diff
    return str(first[0]) if isinstance(first, tuple) and first else ""


def squawk_range(revision: object) -> str | None:
    """The offline range of one migration; None for a merge, which has no SQL of its own to lint
    (its parents are linted on their own)."""
    down = getattr(revision, "down_revision", None)
    current = str(getattr(revision, "revision", ""))
    if isinstance(down, tuple | list):
        return None
    return f"{down}:{current}" if down else current


def squawk() -> list[str]:
    """Squawk on the SQL of each migration alone, so a table is not new to a later migration."""
    tool = shutil.which("squawk") or str(BIN / "squawk")
    scripts = ScriptDirectory.from_config(config())
    found = []
    for revision in reversed(list(scripts.walk_revisions())):
        step = squawk_range(revision)
        if step is None:
            continue
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            command.upgrade(config(database_url(get_settings())), step, sql=True)
        sql = buffer.getvalue()
        if "CREATE" not in sql.upper() and "ALTER" not in sql.upper():
            continue
        result = subprocess.run(
            [tool, "--exclude", SQUAWK_EXCLUDED], input=sql, capture_output=True, text=True, check=False
        )
        if result.returncode:
            found.append(f"Squawk on migration {revision.revision}:\n{result.stdout}{result.stderr}")
    return found


def schema_compare() -> list[str]:
    result = subprocess.run([sys.executable, "-m", "scripts.schema_compare"], cwd=API, check=False)
    return [] if result.returncode == 0 else ["schema comparison failed (above)"]


def main() -> int:
    problems: list[str] = []
    for check in (one_head, models_match_migrations, squawk, schema_compare):
        problems.extend(check())
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    if not problems:
        print("database checks: ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
