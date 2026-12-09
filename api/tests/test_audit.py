"""The audit columns from the principal (core US-32, ADR-0068; GR-DATA-006), on PostgreSQL.

Managed by ai-factory-core (stack package `fastapi`): do not edit. The tests build their own user
table and audited table in a scratch schema, so they run before a product has a data model.
"""

from __future__ import annotations

import datetime
import importlib
import json
import secrets
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import (
    BigInteger,
    DateTime,
    Engine,
    Identity,
    String,
    column,
    create_engine,
    event,
    func,
    select,
    table,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.core import audit
from app.core.auth import Principal, get_validator
from app.core.db import get_session
from tests.oidc_issuer import Issuer

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "docs" / "generated" / "data-model" / "model.json"
CFG = audit.configuration()


class Base(DeclarativeBase):
    """The scratch tables' own metadata: never the product's `app.core.db.Base`."""


class Widget(Base):
    """An audited table; attribute names differ from the column names on purpose."""

    __tablename__ = "widget"

    widget_key: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    widget_name: Mapped[str] = mapped_column(String(200))
    created: Mapped[datetime.datetime] = mapped_column(
        f"{CFG.prefix}_create_ts", DateTime(timezone=True), server_default=func.now()
    )
    created_by: Mapped[int] = mapped_column(CFG.create_by, BigInteger)
    updated: Mapped[datetime.datetime] = mapped_column(
        CFG.update_ts, DateTime(timezone=True), server_default=func.now()
    )
    updated_by: Mapped[int] = mapped_column(CFG.update_by, BigInteger)


class Plain(Base):
    """A table without audit columns (a subtype, say)."""

    __tablename__ = "plain"

    plain_key: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)


USERS = f"""
CREATE TABLE {CFG.user_table} (
    {CFG.user_key} bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subject_id varchar(100) NOT NULL UNIQUE,
    {CFG.prefix}_create_ts timestamp with time zone DEFAULT now() NOT NULL,
    {CFG.create_by} bigint NOT NULL REFERENCES {CFG.user_table},
    {CFG.update_ts} timestamp with time zone DEFAULT now() NOT NULL,
    {CFG.update_by} bigint NOT NULL REFERENCES {CFG.user_table}
);
"""
SYSTEM_USER = "\n".join(
    [
        " ".join(
            ["INSERT INTO", CFG.user_table, f"({CFG.user_key}, subject_id, {CFG.create_by}, {CFG.update_by})"]
        ),
        "OVERRIDING SYSTEM VALUE VALUES (1, 'system', 1, 1);",
        f"SELECT setval(pg_get_serial_sequence('{CFG.user_table}', '{CFG.user_key}'), 1);",
    ]
)


def scratch_engine(db_engine: Engine, *statements: str) -> Iterator[Engine]:
    schema = f"audit_{secrets.token_hex(4)}"
    with db_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_engine(db_engine.url)

    @event.listens_for(engine, "connect")
    def search_path(connection: object, record: object) -> None:
        cursor = connection.cursor()  # type: ignore[attr-defined]
        cursor.execute(f'SET search_path TO "{schema}"')
        cursor.close()
        connection.commit()  # type: ignore[attr-defined]  # else the pool's reset rolls the SET back

    try:
        with engine.begin() as connection:
            for statement in statements:
                connection.exec_driver_sql(statement)
            Base.metadata.create_all(connection)
        yield engine
    finally:
        engine.dispose()
        with db_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))


@pytest.fixture
def scratch(db_engine: Engine) -> Iterator[Engine]:
    yield from scratch_engine(db_engine, USERS, SYSTEM_USER)


def caller(subject: str) -> Principal:
    return Principal(subject=subject)


def users(engine: Engine) -> dict[str, tuple[int, int, int]]:
    """subject -> (key, created by, updated by)."""
    rows = table(
        CFG.user_table,
        column("subject_id"),
        column(CFG.user_key),
        column(CFG.create_by),
        column(CFG.update_by),
    )
    with engine.connect() as connection:
        found = connection.execute(select(rows))
        return {row[0]: (row[1], row[2], row[3]) for row in found}


@pytest.mark.db
def test_a_first_write_creates_the_user_row_by_the_system_user(scratch: Engine) -> None:
    with Session(scratch) as session:
        audit.bind(session, caller("subject-a"))
        widget = Widget(widget_name="a")
        session.add(widget)
        session.commit()
        key, created_by, updated_by = users(scratch)["subject-a"]
        assert (created_by, updated_by) == (1, 1)
        assert (widget.created_by, widget.updated_by) == (key, key)
        assert key == 2


@pytest.mark.db
def test_an_update_changes_only_the_update_user_and_time(scratch: Engine) -> None:
    with Session(scratch) as session:
        audit.bind(session, caller("subject-a"))
        widget = Widget(widget_name="a")
        session.add(widget)
        session.commit()
        first, created = widget.created_by, widget.created
    with Session(scratch) as session:
        audit.bind(session, caller("subject-b"))
        again = session.get_one(Widget, widget.widget_key)
        before = again.updated
        session.commit()  # loaded, not changed: nothing stamped
        assert again.updated_by == first
        again.widget_name = "b"
        session.commit()
        assert again.updated_by == users(scratch)["subject-b"][0]
        assert again.updated > before
        assert (again.created_by, again.created) == (first, created)


@pytest.mark.db
def test_an_unbound_flush_fails_naming_both_sessions(scratch: Engine) -> None:
    with Session(scratch) as session:
        session.add(Widget(widget_name="a"))
        with pytest.raises(audit.AuditError, match=r"AuditedSession.*system_session"):
            session.flush()


@pytest.mark.db
def test_a_row_without_audit_columns_needs_no_caller(scratch: Engine) -> None:
    with Session(scratch) as session:
        session.add(Plain())
        session.commit()
    assert users(scratch).keys() == {"system"}


@pytest.mark.db
def test_a_system_session_attributes_to_the_system_user(scratch: Engine) -> None:
    with Session(scratch) as session:
        audit.system_session(session)
        widget = Widget(widget_name="job")
        session.add(widget)
        session.commit()
        assert (widget.created_by, widget.updated_by) == (1, 1)
    assert users(scratch).keys() == {"system"}


def waiting_on_a_lock(engine: Engine) -> bool:
    with engine.connect() as connection:
        waiting = connection.execute(
            text(
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE datname = current_database() AND wait_event_type = 'Lock'"
            )
        ).scalar()
    return bool(waiting)


@pytest.mark.db
def test_two_first_writes_of_one_subject_give_one_user_row(scratch: Engine) -> None:
    factory = sessionmaker(bind=scratch)
    keys: list[int] = []
    with factory() as first:
        keys.append(audit.user_key(audit.bind(first, caller("subject-c"))))

        def second() -> None:
            with factory() as other:
                keys.append(audit.user_key(audit.bind(other, caller("subject-c"))))
                other.commit()

        thread = threading.Thread(target=second)
        thread.start()
        deadline = time.monotonic() + 10
        while not waiting_on_a_lock(scratch):  # the second insert waits on the first's row
            assert time.monotonic() < deadline, "the second insert never waited on the first"
            time.sleep(0.05)
        first.commit()
        thread.join(timeout=10)
    assert len(keys) == 2
    assert keys[0] == keys[1]
    assert sorted(users(scratch)) == ["subject-c", "system"]


@pytest.mark.db
def test_a_missing_system_user_is_named(db_engine: Engine) -> None:
    for engine in scratch_engine(db_engine, USERS):
        with Session(engine) as session:
            audit.bind(session, caller("subject-a"))
            session.add(Widget(widget_name="a"))
            with pytest.raises(audit.AuditError, match=r"system user.*baseline migration"):
                session.flush()


@pytest.mark.db
def test_a_not_null_column_of_the_user_table_is_named(db_engine: Engine) -> None:
    extra = f"ALTER TABLE {CFG.user_table} ADD COLUMN user_name varchar(200) NOT NULL DEFAULT 'x'"
    drop = f"ALTER TABLE {CFG.user_table} ALTER COLUMN user_name DROP DEFAULT"
    for engine in scratch_engine(db_engine, USERS, SYSTEM_USER, extra, drop):
        with Session(engine) as session:
            audit.bind(session, caller("subject-a"))
            session.add(Widget(widget_name="a"))
            with pytest.raises(audit.AuditError, match=rf"{CFG.user_table}\.user_name is NOT NULL"):
                session.flush()


def test_the_system_subject_is_reserved() -> None:
    with Session() as session, pytest.raises(audit.AuditError, match="reserved"):
        audit.bind(session, caller(audit.SYSTEM_SUBJECT))


def test_a_token_of_the_system_subject_is_refused_with_403() -> None:
    issuer = Issuer()
    app = FastAPI()
    from app.core import problems

    problems.install(app)

    def no_database() -> Iterator[Session]:
        yield Session()

    @app.get("/v1/probe")
    def probe(session: audit.AuditedSession) -> dict[str, bool]:
        return {"bound": session is not None}

    app.dependency_overrides[get_session] = no_database
    validator = issuer.validator()
    app.dependency_overrides[get_validator] = lambda: validator
    with TestClient(app, raise_server_exceptions=False) as client:
        subject = issuer.profile.subject
        assert client.get("/v1/probe", headers=issuer.bearer(**{subject: "subject-a"})).status_code == 200
        refused = client.get("/v1/probe", headers=issuer.bearer(**{subject: audit.SYSTEM_SUBJECT}))
        assert refused.status_code == 403


def test_the_configuration_matches_the_model() -> None:
    """AUDIT_PREFIX and USER_TABLE of app/core/db.py are the model's (data-model.audit-prefix and
    data-model.user-table of .factory/factory.yaml); a product without a package yet has nothing to
    compare."""
    if not MODEL.is_file():
        pytest.skip("no docs/generated/data-model/model.json yet: nothing to compare")
    model = json.loads(MODEL.read_text(encoding="utf-8"))["model"]
    found = {"AUDIT_PREFIX": CFG.prefix, "USER_TABLE": CFG.user_table}
    expected = {"AUDIT_PREFIX": model["audit_prefix"], "USER_TABLE": model["user_table"]}
    assert found == expected, f"set {expected} in app/core/db.py (the model's audit prefix and user table)"


def test_the_baseline_seeds_the_subject_the_helper_reserves() -> None:
    """scripts/baseline_migration.py (the product's) writes the system user this module looks for."""
    baseline = importlib.import_module("scripts.baseline_migration")
    assert getattr(baseline, "SYSTEM_SUBJECT", audit.SYSTEM_SUBJECT) == audit.SYSTEM_SUBJECT
    if hasattr(baseline, "audit_names"):
        assert baseline.audit_names(ROOT / "missing.json") == ("audit", "app_user")
