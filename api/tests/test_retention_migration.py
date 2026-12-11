"""Migration 0003 moves stored reports to the 7 days of FR-24 on PostgreSQL (US-07 story 3: FR-005,
SC-004; spec Q1).

Each test migrates a throwaway database to 0002, stores reports with the 30 days of FR-13 and the old
purge's effects (with SQL: the current models are newer than these revisions), and upgrades it: the
upgrade changes only the expiry times, never a file, a record or a stored status, and a report past
its new expiry is answered as expired until the purge removes its file.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import sessionmaker

from app.core.audit import system_session
from app.reports.service import purge
from tests.migration_rows import Database, consumer, database_at, rendered_report, report_row, system_key
from tests.oidc_issuer import Issuer
from tests.report_requests import client, token

pytestmark = pytest.mark.db

THIRTY_DAYS = timedelta(days=30)
SEVEN_DAYS = timedelta(days=7)


@pytest.fixture
def database() -> Iterator[Database]:
    """A throwaway database at revision 0002, before the 7 days."""
    yield from database_at("0002")


def stored_30_days(database: Database, owner: int, age: timedelta) -> uuid.UUID:
    """A report generated `age` ago with the 30-day expiry of FR-13; past it, as the old purge left
    it (expired, no file)."""
    expired = age >= THIRTY_DAYS
    generated = datetime.now(UTC) - age
    status = "expired" if expired else "available"
    return rendered_report(database, owner, generated, THIRTY_DAYS, status=status, file=not expired)


def stored(database: Database, uid: uuid.UUID) -> tuple[timedelta, str, bool] | None:
    """Expiry minus generation, the stored status and whether the file exists; None when deleted."""
    row = report_row(database, uid)
    if row is None:
        return None
    return row["expiry_ts"] - row["generation_ts"], row["report_status_code"], row["has_file"]


def test_the_upgrade_moves_every_report_to_7_days_and_deletes_nothing(database: Database) -> None:
    owner = consumer(database, "formula-maker")
    young = stored_30_days(database, owner, timedelta(days=2))
    past_new_expiry = stored_30_days(database, owner, timedelta(days=10))
    expired = stored_30_days(database, owner, timedelta(days=40))
    assert stored(database, past_new_expiry) == (THIRTY_DAYS, "available", True)

    database.migrate("0003")

    assert stored(database, young) == (SEVEN_DAYS, "available", True)
    assert stored(database, past_new_expiry) == (SEVEN_DAYS, "available", True)
    assert stored(database, expired) == (SEVEN_DAYS, "expired", False)


def test_the_upgrade_records_the_system_user_as_the_updater(database: Database) -> None:
    uid = stored_30_days(database, consumer(database, "formula-maker"), timedelta(days=2))
    before = datetime.now(UTC)

    database.migrate("0003")

    row = report_row(database, uid)
    assert row is not None
    assert row["audit_update_by_consumer_key"] == system_key(database)
    assert row["audit_update_ts"] >= before


def test_a_report_past_its_new_expiry_answers_expired_until_the_purge_removes_its_file(
    app: FastAPI, database: Database
) -> None:
    uid = stored_30_days(database, consumer(database, "formula-maker"), timedelta(days=10))

    database.migrate("head")  # the code that reads it is the current one

    issuer = Issuer()
    sessions = sessionmaker(bind=database.engine, expire_on_commit=False)
    reader = token(issuer, "formula-maker", ["Report.Reader"])
    with client(app, sessions, issuer) as api:
        assert api.get(f"/v1/reports/{uid}", headers=reader).json()["reportStatusCode"] == "expired"
        assert api.get(f"/v1/reports/{uid}/file", headers=reader).status_code == 410
        # Migration 0006 dropped the files stored in the database (T-03 Q1); the record stays.
        assert stored(database, uid) == (SEVEN_DAYS, "available", False)
        with sessions() as session:
            system_session(session)
            purge(session, datetime.now(UTC))
            session.commit()
        assert stored(database, uid) == (SEVEN_DAYS, "expired", False)
        assert api.get(f"/v1/reports/{uid}/file", headers=reader).status_code == 410


def test_the_downgrade_gives_30_days_back_only_to_reports_still_available(database: Database) -> None:
    owner = consumer(database, "formula-maker")
    young = stored_30_days(database, owner, timedelta(days=2))
    expired = stored_30_days(database, owner, timedelta(days=40))
    database.migrate("0003")
    # The updater as before 0003, so the downgrade's shows.
    database.execute(
        "UPDATE report SET audit_update_by_consumer_key = audit_create_by_consumer_key, "
        "audit_update_ts = audit_create_ts"
    )
    before = datetime.now(UTC)

    database.migrate("0002", down=True)

    assert stored(database, young) == (THIRTY_DAYS, "available", True)
    assert stored(database, expired) == (SEVEN_DAYS, "expired", False)
    system = system_key(database)
    young_row, expired_row = report_row(database, young), report_row(database, expired)
    assert young_row is not None
    assert expired_row is not None
    assert young_row["audit_update_by_consumer_key"] == system
    assert young_row["audit_update_ts"] >= before
    assert expired_row["audit_update_by_consumer_key"] != system
    assert expired_row["audit_update_ts"] < before
