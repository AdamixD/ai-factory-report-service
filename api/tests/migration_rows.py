"""Rows of the report tables written and read with SQL, for the tests of a migration (US-06, US-07).

A migration test runs a throwaway database at an older revision, where the models of the current
code do not fit the tables; these helpers use only the columns every revision since 0002 has.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, Engine, create_engine, text

from tests.databases import throwaway_database

API = Path(__file__).resolve().parents[1]


@dataclass
class Database:
    url: URL
    engine: Engine

    def migrate(self, revision: str, *, down: bool = False) -> None:
        config = Config(str(API / "alembic.ini"))
        config.attributes["url"] = self.url
        (command.downgrade if down else command.upgrade)(config, revision)

    def execute(self, sql: str, **values: Any) -> list[Any]:
        with self.engine.begin() as connection:
            result = connection.execute(text(sql), values)
            return list(result) if result.returns_rows else []


def database_at(revision: str) -> Iterator[Database]:
    """A throwaway database migrated to `revision` (a generator for a fixture)."""
    with throwaway_database() as url:
        engine = create_engine(url)
        try:
            db = Database(url, engine)
            db.migrate(revision)
            yield db
        finally:
            engine.dispose()


def consumer(db: Database, subject: str) -> int:
    """The key of the consumer `subject`, created by the system user."""
    rows = db.execute(
        "INSERT INTO consumer (subject_id, audit_create_by_consumer_key, audit_update_by_consumer_key) "
        "VALUES (:subject, :system, :system) RETURNING consumer_key",
        subject=subject,
        system=system_key(db),
    )
    return int(rows[0][0])


def rendered_report(
    db: Database,
    owner: int,
    generated: datetime,
    expiry: timedelta,
    *,
    status: str = "available",
    file: bool = True,
) -> uuid.UUID:
    """A recipe card rendered at `generated` that expires `expiry` later, with its file if `file`."""
    rows = db.execute(
        "INSERT INTO report (consumer_key, report_type_code, format_code, template_version_num, "
        "report_status_code, generation_ts, expiry_ts, page_cnt, file_name, file_size_cnt, "
        "audit_create_by_consumer_key, audit_update_by_consumer_key) VALUES (:owner, 'recipe_card', "
        "'pdf', '2', :status, :generated, :expiry, 1, 'KN-07_v3.pdf', 3, :owner, :owner) "
        "RETURNING report_key, report_uid",
        owner=owner,
        status=status,
        generated=generated,
        expiry=generated + expiry,
    )
    key, uid = rows[0]
    if file:
        db.execute(
            "INSERT INTO report_file (report_key, file_bin, audit_create_by_consumer_key) "
            "VALUES (:key, :content, :owner)",
            key=key,
            content=b"pdf",
            owner=owner,
        )
    return uuid.UUID(str(uid))


def report_row(db: Database, uid: uuid.UUID) -> dict[str, Any] | None:
    """The report's columns and whether its file exists; None when the record is gone."""
    rows = db.execute(
        "SELECT r.*, EXISTS (SELECT 1 FROM report_file f WHERE f.report_key = r.report_key) AS has_file "
        "FROM report r WHERE r.report_uid = :uid",
        uid=uid,
    )
    return dict(rows[0]._mapping) if rows else None


def system_key(db: Database) -> int:
    """The key of the system user, row 1 of every revision's consumer table."""
    return int(db.execute("SELECT consumer_key FROM consumer WHERE subject_id = 'system'")[0][0])
