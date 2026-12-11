"""Migration 0006 moves report files out of the database (T-03, FR-008 of its spec; the product
owner's Q1): `report_file.file_bin` becomes `blob_name`, and the files stored so far are dropped.

Each test migrates a throwaway database to 0005, stores reports with their files in the database (with
SQL: the current models are newer than that revision), and upgrades it: the files go, every report
record stays as it was, and a download answers 410 like an expired file.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import sessionmaker

from tests.migration_rows import Database, consumer, database_at, report_row
from tests.oidc_issuer import Issuer
from tests.report_requests import client, token

pytestmark = pytest.mark.db


@pytest.fixture
def database() -> Iterator[Database]:
    """A throwaway database at revision 0005, before report files moved to Blob Storage."""
    yield from database_at("0005")


def available_with_file(database: Database, owner: int) -> uuid.UUID:
    """A recipe card rendered a day ago, available for 6 more days, with its file in the row (0005)."""
    generated = datetime.now(UTC) - timedelta(days=1)
    rows = database.execute(
        "INSERT INTO report (consumer_key, report_type_code, format_code, template_version_num, "
        "acceptance_ts, report_status_code, generation_ts, expiry_ts, page_cnt, file_name, file_size_cnt, "
        "audit_create_by_consumer_key, audit_update_by_consumer_key) VALUES (:owner, 'recipe_card', "
        "'pdf', '2', :generated, 'available', :generated, :expiry, 1, 'KN-07_v3.pdf', 3, :owner, :owner) "
        "RETURNING report_key, report_uid",
        owner=owner,
        generated=generated,
        expiry=generated + timedelta(days=7),
    )
    key, uid = rows[0]
    database.execute(
        "INSERT INTO report_file (report_key, file_bin, audit_create_by_consumer_key) "
        "VALUES (:key, :content, :owner)",
        key=key,
        content=b"pdf",
        owner=owner,
    )
    return uuid.UUID(str(uid))


def columns(database: Database) -> set[str]:
    rows = database.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'report_file'"
    )
    return {row[0] for row in rows}


def test_the_upgrade_drops_the_stored_files_and_keeps_every_report(database: Database) -> None:
    owner = consumer(database, "formula-maker")
    uid = available_with_file(database, owner)
    before = report_row(database, uid)
    assert before is not None
    assert before["has_file"]

    database.migrate("0006")

    after = report_row(database, uid)
    assert after is not None
    assert not after["has_file"]
    assert {**after, "has_file": True} == before
    assert "blob_name" in columns(database)
    assert "file_bin" not in columns(database)


def test_a_report_whose_file_was_dropped_answers_410(app: FastAPI, database: Database) -> None:
    owner = consumer(database, "formula-maker")
    uid = available_with_file(database, owner)
    database.migrate("head")

    issuer = Issuer()
    reader = token(issuer, "formula-maker", ["Report.Reader"])
    with client(app, sessionmaker(bind=database.engine), issuer) as api:
        assert api.get(f"/v1/reports/{uid}", headers=reader).json()["reportStatusCode"] == "available"
        answer = api.get(f"/v1/reports/{uid}/file", headers=reader)
    assert answer.status_code == 410
    assert answer.json()["code"] == "report-expired"


def test_the_downgrade_restores_the_column_on_an_empty_table(database: Database) -> None:
    database.migrate("0006")
    database.migrate("0005", down=True)
    assert "file_bin" in columns(database)
    assert "blob_name" not in columns(database)
    assert database.execute("SELECT count(*) FROM report_file")[0][0] == 0
