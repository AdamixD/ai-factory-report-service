"""The request limit per consumer on the counter every API replica shares (NFR-02, ADR-0003; T-02).

Each test makes its own application (`create_app`, so the setting's default of 20 applies) and its
own subjects, because the counts live in the test database the whole session shares. A burst starts
at the beginning of a second of the database clock, and is repeated with fresh subjects in the rare
case that it still crossed into the next second, so the window never splits a test's calls.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Engine, create_engine, func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from app.core import readiness
from app.core.audit import SYSTEM_SUBJECT
from app.core.db import database_url, get_session
from app.core.settings import get_settings
from app.main import create_app
from app.reports.models import Consumer
from app.request_limit.models import RequestCount
from app.request_limit.repository import count_call, system_user_key
from tests.oidc_issuer import Issuer
from tests.report_requests import client, token

pytestmark = pytest.mark.db

LIMIT = 20
WRITER = ["RecipeCard.Writer"]
READER = ["Report.Reader"]


@pytest.fixture
def issuer() -> Issuer:
    return Issuer()


@pytest.fixture
def sessions(db_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=db_engine, expire_on_commit=False)


@contextmanager
def instances(count: int, sessions: sessionmaker[Session], issuer: Issuer) -> Iterator[list[TestClient]]:
    """`count` application instances, each with its own app state, on the one test database."""
    with ExitStack() as stack:
        yield [stack.enter_context(client(create_app(), sessions, issuer)) for _ in range(count)]


def subject() -> str:
    return f"consumer-{secrets.token_hex(4)}"


def system_key(sessions: sessionmaker[Session]) -> int:
    """The system user's key, read straight from the user table (independent of app.core.audit)."""
    with sessions() as session:
        key = session.scalar(select(Consumer.consumer_key).where(Consumer.subject_id == SYSTEM_SUBJECT))
    assert key is not None
    return key


def creators(sessions: sessionmaker[Session], name: str) -> set[int]:
    """Who created the counts of `name`."""
    with sessions() as session:
        return set(
            session.scalars(
                select(RequestCount.audit_create_by_consumer_key).where(RequestCount.subject_id == name)
            )
        )


def windows(sessions: sessionmaker[Session], *subjects: str) -> int:
    """How many seconds hold counts of `subjects`."""
    with sessions() as session:
        return (
            session.scalar(
                select(func.count()).select_from(RequestCount).where(RequestCount.subject_id.in_(subjects))
            )
            or 0
        )


def calls(sessions: sessionmaker[Session], name: str) -> int:
    """The calls of `name` counted in its seconds."""
    with sessions() as session:
        return (
            session.scalar(
                select(func.coalesce(func.sum(RequestCount.call_cnt), 0)).where(
                    RequestCount.subject_id == name
                )
            )
            or 0
        )


def start_of_second(sessions: sessionmaker[Session]) -> None:
    """Wait for the next second of the database clock to begin."""
    with sessions() as session:
        fraction = session.scalar(text("SELECT extract(epoch FROM clock_timestamp()) % 1"))
    time.sleep(1.02 - float(fraction or 0))


def in_one_second(sessions: sessionmaker[Session], test: Callable[[str, str], None]) -> None:
    """Run `test(first, second)` with fresh subjects at the start of a second, again if its calls
    crossed into the next second (each subject must have counts in one second only)."""
    for _ in range(3):
        first, second = subject(), subject()
        start_of_second(sessions)
        try:
            test(first, second)
        except AssertionError:
            if windows(sessions, first) > 1 or windows(sessions, second) > 1:
                continue
            raise
        return
    pytest.fail("three bursts in a row crossed a second of the database clock")


def create(api: TestClient, issuer: Issuer, name: str) -> Response:
    """An empty recipe card of `name`: refused with 422 after the call is counted, nothing rendered."""
    return api.post("/v1/recipe-cards", json={}, headers=token(issuer, name, WRITER))


def assert_limited(answer: Response) -> None:
    assert answer.status_code == 429
    assert answer.headers["Retry-After"] == "1"
    assert answer.headers["content-type"].startswith("application/problem+json")
    assert answer.json()["status"] == 429


def test_the_21st_create_in_a_second_gets_429_and_another_consumer_does_not(
    sessions: sessionmaker[Session], issuer: Issuer
) -> None:
    with instances(1, sessions, issuer) as (api,):

        def burst(first: str, second: str) -> None:
            for _ in range(LIMIT):
                assert create(api, issuer, first).status_code == 422
            assert_limited(create(api, issuer, first))
            assert create(api, issuer, second).status_code == 422
            # Counts stored through the API are created by the system user (the dependency's creator).
            assert creators(sessions, first) == creators(sessions, second) == {system_key(sessions)}

        in_one_second(sessions, burst)


def test_reads_count_against_the_same_limit(sessions: sessionmaker[Session], issuer: Issuer) -> None:
    with instances(1, sessions, issuer) as (api,):

        def burst(first: str, _: str) -> None:
            # A reportId that is not a UUID is refused with 422 after the call is counted.
            reader = token(issuer, first, READER)
            for path in ["/v1/reports/not-a-uuid"] * 10 + ["/v1/reports/not-a-uuid/file"] * 10:
                assert api.get(path, headers=reader).status_code == 422
            for path in ["/v1/reports/not-a-uuid", "/v1/reports/not-a-uuid/file"]:
                assert_limited(api.get(path, headers=reader))

        in_one_second(sessions, burst)


def test_two_instances_on_one_database_share_one_limit(
    sessions: sessionmaker[Session], issuer: Issuer
) -> None:
    """ADR-0003's confirmation: the 21st call of one subject within a second is refused whichever
    instance receives it; another subject is not affected (SC-001, SC-002)."""
    with instances(2, sessions, issuer) as (one, two):

        def burst(first: str, second: str) -> None:
            for index in range(LIMIT):
                api = one if index % 2 else two
                assert create(api, issuer, first).status_code == 422
            for api in (one, two):
                assert_limited(create(api, issuer, first))
                assert create(api, issuer, second).status_code == 422

        in_one_second(sessions, burst)


def test_a_refused_call_still_counts_and_the_next_second_is_free(
    sessions: sessionmaker[Session], issuer: Issuer
) -> None:
    with instances(1, sessions, issuer) as (api,):

        def burst(first: str, second: str) -> None:
            for _ in range(LIMIT):
                assert create(api, issuer, first).status_code == 422
            for _ in range(2):
                assert_limited(create(api, issuer, first))
            assert calls(sessions, first) == LIMIT + 2  # the two refused calls are counted too
            names.append(first)

        names: list[str] = []
        in_one_second(sessions, burst)
        # Outside the retried burst: the subject's one second moves one second back.
        assert windows(sessions, names[-1]) == 1
        with sessions() as session:
            session.execute(
                update(RequestCount)
                .where(RequestCount.subject_id == names[-1])
                .values(window_ts=RequestCount.window_ts - text("interval '1 second'"))
            )
            session.commit()
        assert create(api, issuer, names[-1]).status_code == 422  # a new second: allowed again


def test_probes_and_refused_tokens_are_not_counted(
    sessions: sessionmaker[Session], issuer: Issuer, database: str
) -> None:
    probe = readiness.Probe(database_url(get_settings(), database))  # /ready of the migrated test database
    with instances(1, sessions, issuer) as (api,):
        api.app.state.rate_limit_per_second = 1  # type: ignore[attr-defined]
        api.app.dependency_overrides[readiness.get_probe] = lambda: probe  # type: ignore[attr-defined]
        with sessions() as session:
            before = session.scalar(select(func.count()).select_from(RequestCount))
        for _ in range(3):
            assert api.get("/health").status_code == 200
            assert api.get("/ready").status_code == 200
            assert api.post("/v1/recipe-cards", json={}).status_code == 401
        with sessions() as session:
            assert session.scalar(select(func.count()).select_from(RequestCount)) == before
    probe.engine.dispose()


def test_a_database_that_cannot_count_fails_the_call(issuer: Issuer) -> None:
    """No fail-open path (ADR-0003): the call answers a 500 problem without details (GR-ERR-004)."""
    app: FastAPI = create_app()
    unreachable = create_engine(database_url(get_settings(), "no_such_database_t02"))

    def session() -> Iterator[Session]:
        with Session(unreachable) as value:
            yield value

    app.dependency_overrides[get_session] = session
    with client(app, sessionmaker(bind=unreachable), issuer) as api:
        app.dependency_overrides[get_session] = session  # client() set the test database's sessions
        answer = api.post("/v1/recipe-cards", json={}, headers=token(issuer, subject(), WRITER))
    unreachable.dispose()
    assert answer.status_code == 500
    assert answer.headers["content-type"].startswith("application/problem+json")
    assert set(answer.json()) == {"type", "title", "status", "trace_id"}


def test_concurrent_calls_are_all_counted(sessions: sessionmaker[Session]) -> None:
    """One atomic statement per call: ten simultaneous calls of one subject count 1..10."""
    results: list[int] = []
    lock = threading.Lock()

    def burst(first: str, _: str) -> None:
        results.clear()
        barrier = threading.Barrier(10)

        def call() -> None:
            with sessions() as session:
                barrier.wait()
                value = count_call(session, first, system_user_key(session))
                session.commit()
            with lock:
                results.append(value)

        threads = [threading.Thread(target=call) for _ in range(10)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sorted(results) == list(range(1, 11))

    in_one_second(sessions, burst)


def test_the_counter_table_is_unlogged_and_created_by_the_system_user(
    sessions: sessionmaker[Session],
) -> None:
    name = subject()
    with sessions() as session:
        assert count_call(session, name, system_user_key(session)) == 1
        session.commit()
        persistence = session.scalar(
            text("SELECT relpersistence FROM pg_class WHERE relname = 'request_cnt'")
        )
        creator = session.scalar(
            select(RequestCount.audit_create_by_consumer_key).where(RequestCount.subject_id == name)
        )
    assert persistence == "u"
    assert creator == system_key(sessions)  # the system user (core US-32)
