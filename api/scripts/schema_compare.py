"""Schema comparison (ADR-0039, ADR-0055): the migrations produce `docs/generated/schema.sql`.

Managed by ai-factory-core (stack package `fastapi`, T-29): do not edit; a change comes from core
with product sync.

Builds two empty databases on the PostgreSQL of `compose.yaml`: one from `schema.sql`, one
from `alembic upgrade head`. Compares tables, columns (type, nullability, default, identity), primary
keys, foreign keys (with their delete rule), unique and check constraints and indexes
through `sqlalchemy.inspect`, and prints every difference with its table and column. Once those are
equal, it compares the comments of tables, columns and constraints (`COMMENT ON`, which carry the
model's logical names, definitions and data classes; core ADR-0093) and prints the statements of the
migration that sets them, for `op.execute` in its upgrade and its downgrade.

- No `schema.sql`, no model table and no migration: nothing is stored yet; skipped with a
  warning. With `No stored entities: <reason>` in `docs/data-model.md` it passes.
- Model tables or migrations without `schema.sql`: fails (derive the model first).
- `schema.sql` without any migration or model table: the model runs ahead of the code (core T-29,
  the P3 pull request of `af-derive-model`); passes with a notice before stage P5 and fails at P5.
  The first P4 story writes the baseline migration and a model for every table.

Usage: uv run python -m scripts.schema_compare   (exit 0 = equal or skipped, 1 = different)
"""

from __future__ import annotations

import importlib
import importlib.util
import pkgutil
import re
import secrets
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, inspect, text

import app
from app.core.db import Base, database_url
from app.core.settings import get_settings
from scripts.gates import FINAL_STAGE, current_stage

API = Path(__file__).resolve().parents[1]
ROOT = API.parent
SCHEMA = ROOT / "docs" / "generated" / "schema.sql"
DATA_MODEL = ROOT / "docs" / "data-model.md"
VERSIONS = API / "migrations" / "versions"
NO_ENTITIES = re.compile(r"^No stored entities:\s*\S", re.MULTILINE)
# Every comment in schema `public` with the target of its COMMENT ON statement (core ADR-0093).
COMMENTS = text(
    """
    SELECT 'TABLE ' || quote_ident(c.relname), d.description
    FROM pg_description d
    JOIN pg_class c ON d.classoid = 'pg_class'::regclass AND d.objoid = c.oid AND d.objsubid = 0
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND c.relname <> 'alembic_version'
    UNION ALL
    SELECT 'COLUMN ' || quote_ident(c.relname) || '.' || quote_ident(a.attname), d.description
    FROM pg_description d
    JOIN pg_class c ON d.classoid = 'pg_class'::regclass AND d.objoid = c.oid
    JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = d.objsubid
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND d.objsubid > 0 AND c.relname <> 'alembic_version'
    UNION ALL
    SELECT 'CONSTRAINT ' || quote_ident(k.conname) || ' ON ' || quote_ident(c.relname), d.description
    FROM pg_description d
    JOIN pg_constraint k ON d.classoid = 'pg_constraint'::regclass AND d.objoid = k.oid
    JOIN pg_class c ON c.oid = k.conrelid
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
    """
)


def model_tables() -> list[str]:
    for module in pkgutil.iter_modules(app.__path__):
        if module.ispkg and importlib.util.find_spec(f"app.{module.name}.models") is not None:
            importlib.import_module(f"app.{module.name}.models")
    return sorted(Base.metadata.tables)


def migrations() -> list[Path]:
    return sorted(p for p in VERSIONS.glob("*.py") if p.name != "__init__.py")


@contextmanager
def scratch_database(admin: Engine, label: str) -> Iterator[Engine]:
    name = f"compare_{label}_{secrets.token_hex(4)}"
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(database_url(get_settings(), name))
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


def identity(value: object) -> str | None:
    """`always` or `by default` for an identity column (GENERATED … AS IDENTITY), None otherwise."""
    if not isinstance(value, dict):
        return None
    return "always" if value.get("always") else "by default"


def describe(engine: Engine) -> dict[str, dict[str, object]]:
    """A comparable description of every table in schema `public`."""
    inspector = inspect(engine)
    dialect = engine.dialect
    tables: dict[str, dict[str, object]] = {}
    for table in sorted(set(inspector.get_table_names()) - {"alembic_version"}):
        tables[table] = {
            "columns": {
                c["name"]: (
                    str(c["type"].compile(dialect=dialect)),
                    c["nullable"],
                    str(c.get("default")),
                    identity(c.get("identity")),
                )
                for c in inspector.get_columns(table)
            },
            "primary key": tuple(inspector.get_pk_constraint(table)["constrained_columns"]),
            "foreign keys": sorted(
                (
                    tuple(fk["constrained_columns"]),
                    fk["referred_table"],
                    tuple(fk["referred_columns"]),
                    str((fk.get("options") or {}).get("ondelete")),
                )
                for fk in inspector.get_foreign_keys(table)
            ),
            "unique": sorted(tuple(u["column_names"]) for u in inspector.get_unique_constraints(table)),
            "checks": sorted(
                re.sub(r"\s+", " ", str(c["sqltext"])) for c in inspector.get_check_constraints(table)
            ),
            "indexes": sorted(
                (tuple(str(col) for col in i["column_names"]), bool(i["unique"]))
                for i in inspector.get_indexes(table)
            ),
        }
    return tables


def differences(expected: dict[str, dict[str, object]], actual: dict[str, dict[str, object]]) -> list[str]:
    found: list[str] = []
    for table in sorted(expected.keys() - actual.keys()):
        found.append(f"table {table}: in schema.sql, not created by the migrations")
    for table in sorted(actual.keys() - expected.keys()):
        found.append(f"table {table}: created by the migrations, not in schema.sql")
    for table in sorted(expected.keys() & actual.keys()):
        want, got = expected[table], actual[table]
        want_columns, got_columns = want["columns"], got["columns"]
        assert isinstance(want_columns, dict)
        assert isinstance(got_columns, dict)
        for column in sorted(want_columns.keys() | got_columns.keys()):
            if want_columns.get(column) != got_columns.get(column):
                found.append(
                    f"table {table}, column {column}: schema.sql has {want_columns.get(column)}, "
                    f"the migrations have {got_columns.get(column)}"
                )
        for part in ("primary key", "foreign keys", "unique", "checks", "indexes"):
            if want[part] != got[part]:
                found.append(
                    f"table {table}, {part}: schema.sql has {want[part]}, the migrations have {got[part]}"
                )
    return found


def comments(engine: Engine) -> dict[str, str]:
    """The comment of every table, column and constraint in schema `public`, by its COMMENT ON target."""
    with engine.connect() as connection:
        return {str(target): str(comment) for target, comment in connection.execute(COMMENTS)}


def sql_literal(value: str | None) -> str:
    return "NULL" if value is None else "'" + value.replace("'", "''") + "'"


def comment_differences(
    expected: dict[str, str], actual: dict[str, str]
) -> tuple[list[str], list[str], list[str]]:
    """The differing comments, and the statements that set schema.sql's (upgrade) and restore the
    migrations' (downgrade)."""
    found: list[str] = []
    upgrade: list[str] = []
    downgrade: list[str] = []
    for target in sorted(expected.keys() | actual.keys()):
        want, got = expected.get(target), actual.get(target)
        if want == got:
            continue
        found.append(f"comment on {target}: schema.sql has {want!r}, the migrations have {got!r}")
        upgrade.append(f"COMMENT ON {target} IS {sql_literal(want)};")
        downgrade.append(f"COMMENT ON {target} IS {sql_literal(got)};")
    return found, upgrade, downgrade


def compare(
    expected: tuple[dict[str, dict[str, object]], dict[str, str]],
    actual: tuple[dict[str, dict[str, object]], dict[str, str]],
) -> tuple[list[str], list[str], list[str]]:
    """The structural differences; only when there are none, the comment differences with their
    upgrade and downgrade statements (a comment of a missing object cannot be set yet)."""
    found = differences(expected[0], actual[0])
    if found:
        return found, [], []
    return comment_differences(expected[1], actual[1])


def migration_hint(upgrade: list[str], downgrade: list[str]) -> str:
    """The lines of a migration that sets the comments, ready to copy (core ADR-0093)."""
    lines = [
        "The migrations must set the comments of docs/generated/schema.sql (core ADR-0093). Add a migration "
        '(uv run alembic revision -m "<change>") with:',
        "def upgrade() -> None:",
        *(f"    op.execute({statement!r})" for statement in upgrade),
        "",
        "",
        "def downgrade() -> None:",
        *(f"    op.execute({statement!r})" for statement in downgrade),
    ]
    return "\n".join(lines)


def main() -> int:
    tables, versions = model_tables(), migrations()
    declared_empty = DATA_MODEL.is_file() and NO_ENTITIES.search(DATA_MODEL.read_text(encoding="utf-8"))
    if not SCHEMA.is_file():
        if tables or versions:
            print(
                "error: model tables or migrations exist but docs/generated/schema.sql does not; "
                "derive the data model first (af-derive-model, scripts/data_model_ddl.py)",
                file=sys.stderr,
            )
            return 1
        if declared_empty:
            print("schema comparison: ok (docs/data-model.md: No stored entities)")
        else:
            print(
                "::warning title=Schema comparison skipped::no schema.sql, no model table and no migration yet"
            )
        return 0
    if not tables and not versions:
        if current_stage() == FINAL_STAGE:
            print(
                f"error: stage {FINAL_STAGE}: docs/generated/schema.sql exists but there is no migration and "
                "no model table; write the baseline migration (scripts/baseline_migration.py) and the models",
                file=sys.stderr,
            )
            return 1
        print(
            "::notice title=Schema comparison::the data model runs ahead of the code: no migration and no "
            "model table yet (the first P4 story writes the baseline migration and the models)"
        )
        return 0
    admin = create_engine(database_url(get_settings(), "postgres"), isolation_level="AUTOCOMMIT")
    try:
        with (
            scratch_database(admin, "schema") as from_schema,
            scratch_database(admin, "migrated") as migrated,
        ):
            with from_schema.begin() as connection:
                connection.exec_driver_sql(SCHEMA.read_text(encoding="utf-8"))
            config = Config(str(API / "alembic.ini"))
            config.attributes["url"] = migrated.url
            command.upgrade(config, "head")
            found, upgrade, downgrade = compare(
                (describe(from_schema), comments(from_schema)), (describe(migrated), comments(migrated))
            )
    finally:
        admin.dispose()
    for line in found:
        print(f"error: {line}", file=sys.stderr)
    if upgrade:
        print(migration_hint(upgrade, downgrade), file=sys.stderr)
        return 1
    if found:
        print(
            "The migrations must produce docs/generated/schema.sql (ADR-0039); comments are compared once "
            "the structure is equal.",
            file=sys.stderr,
        )
        return 1
    print(f"schema comparison: ok ({len(tables)} model table(s), {len(versions)} migration(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
