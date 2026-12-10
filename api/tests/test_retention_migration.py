"""Migration 0003 moves stored reports to the 7 days of FR-24 on PostgreSQL (US-07 story 3: FR-005,
SC-004; spec Q1).

Each test migrates a throwaway database to 0002, stores reports with the 30 days of FR-13 through
the API and the old purge's effects, and upgrades it: the upgrade changes only the expiry times,
never a file, a record or a stored status, and a report past its new expiry is answered as expired
until the purge removes its file.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import URL, create_engine, delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.audit import system_session, user_key
from app.reports.models import Report, ReportFile
from app.reports.service import purge
from tests.databases import throwaway_database
from tests.oidc_issuer import Issuer
from tests.report_requests import client, create, token

pytestmark = pytest.mark.db

API = Path(__file__).resolve().parents[1]
THIRTY_DAYS = timedelta(days=30)
SEVEN_DAYS = timedelta(days=7)


@dataclass
class Database:
    url: URL
    sessions: sessionmaker[Session]

    def migrate(self, revision: str, *, down: bool = False) -> None:
        config = Config(str(API / "alembic.ini"))
        config.attributes["url"] = self.url
        (command.downgrade if down else command.upgrade)(config, revision)


@pytest.fixture
def database() -> Iterator[Database]:
    """A throwaway database at revision 0002, before the 7 days."""
    with throwaway_database() as url:
        engine = create_engine(url)
        try:
            db = Database(url, sessionmaker(bind=engine, expire_on_commit=False))
            db.migrate("0002")
            yield db
        finally:
            engine.dispose()


@pytest.fixture
def issuer() -> Issuer:
    return Issuer()


@pytest.fixture
def api(app: FastAPI, database: Database, issuer: Issuer) -> Iterator[TestClient]:
    with client(app, database.sessions, issuer) as test_client:
        yield test_client


def stored_30_days(api: TestClient, issuer: Issuer, database: Database, age: timedelta) -> uuid.UUID:
    """A report generated `age` ago with the 30-day expiry of FR-13; past it, as the old purge left
    it (expired, no file)."""
    uid = uuid.UUID(create(api, issuer)["id"])
    generated = datetime.now(UTC) - age
    with database.sessions() as session:
        session.execute(
            update(Report)
            .where(Report.report_uid == uid)
            .values(generation_ts=generated, expiry_ts=generated + THIRTY_DAYS)
        )
        if age >= THIRTY_DAYS:
            key = select(Report.report_key).where(Report.report_uid == uid).scalar_subquery()
            session.execute(delete(ReportFile).where(ReportFile.report_key == key))
            session.execute(
                update(Report).where(Report.report_uid == uid).values(report_status_code="expired")
            )
        session.commit()
    return uid


def stored(database: Database, uid: uuid.UUID) -> tuple[timedelta, str, bool] | None:
    """Expiry minus generation, the stored status and whether the file exists; None when deleted."""
    with database.sessions() as session:
        report = session.scalars(select(Report).where(Report.report_uid == uid)).one_or_none()
        if report is None:
            return None
        has_file = session.get(ReportFile, report.report_key) is not None
        return report.expiry_ts - report.generation_ts, report.report_status_code, has_file


def test_the_upgrade_moves_every_report_to_7_days_and_deletes_nothing(
    api: TestClient, issuer: Issuer, database: Database
) -> None:
    young = stored_30_days(api, issuer, database, timedelta(days=2))
    past_new_expiry = stored_30_days(api, issuer, database, timedelta(days=10))
    expired = stored_30_days(api, issuer, database, timedelta(days=40))
    assert stored(database, past_new_expiry) == (THIRTY_DAYS, "available", True)

    database.migrate("0003")

    assert stored(database, young) == (SEVEN_DAYS, "available", True)
    assert stored(database, past_new_expiry) == (SEVEN_DAYS, "available", True)
    assert stored(database, expired) == (SEVEN_DAYS, "expired", False)


def test_the_upgrade_records_the_system_user_as_the_updater(
    api: TestClient, issuer: Issuer, database: Database
) -> None:
    uid = stored_30_days(api, issuer, database, timedelta(days=2))
    before = datetime.now(UTC)

    database.migrate("0003")

    with database.sessions() as session:
        system_session(session)
        report = session.scalars(select(Report).where(Report.report_uid == uid)).one()
        assert report.audit_update_by_consumer_key == user_key(session)
        assert report.audit_update_ts >= before


def test_a_report_past_its_new_expiry_answers_expired_until_the_purge_removes_its_file(
    api: TestClient, issuer: Issuer, database: Database
) -> None:
    uid = stored_30_days(api, issuer, database, timedelta(days=10))
    reader = token(issuer, "formula-maker", ["Report.Reader"])
    assert api.get(f"/v1/reports/{uid}/file", headers=reader).status_code == 200

    database.migrate("0003")

    assert api.get(f"/v1/reports/{uid}", headers=reader).json()["reportStatusCode"] == "expired"
    assert api.get(f"/v1/reports/{uid}/file", headers=reader).status_code == 410
    assert stored(database, uid) == (SEVEN_DAYS, "available", True)
    with database.sessions() as session:
        system_session(session)
        purge(session, datetime.now(UTC))
        session.commit()
    assert stored(database, uid) == (SEVEN_DAYS, "expired", False)
    assert api.get(f"/v1/reports/{uid}/file", headers=reader).status_code == 410


def test_the_downgrade_gives_30_days_back_only_to_reports_still_available(
    api: TestClient, issuer: Issuer, database: Database
) -> None:
    young = stored_30_days(api, issuer, database, timedelta(days=2))
    expired = stored_30_days(api, issuer, database, timedelta(days=40))
    database.migrate("0003")
    with database.sessions() as session:  # the updater as before 0003, so the downgrade's shows
        session.execute(
            update(Report).values(
                audit_update_by_consumer_key=Report.audit_create_by_consumer_key,
                audit_update_ts=Report.audit_create_ts,
            )
        )
        session.commit()
    before = datetime.now(UTC)

    database.migrate("0002", down=True)

    assert stored(database, young) == (THIRTY_DAYS, "available", True)
    assert stored(database, expired) == (SEVEN_DAYS, "expired", False)
    with database.sessions() as session:
        system_session(session)
        system = user_key(session)
        rows = {
            r.report_uid: r
            for r in session.scalars(select(Report).where(Report.report_uid.in_([young, expired])))
        }
        assert rows[young].audit_update_by_consumer_key == system
        assert rows[young].audit_update_ts >= before
        assert rows[expired].audit_update_by_consumer_key != system
        assert rows[expired].audit_update_ts < before
