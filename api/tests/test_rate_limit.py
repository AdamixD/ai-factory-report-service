"""The request limit per consumer (NFR-02, US-02 story 4); no database is needed."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.auth import get_validator
from app.core.rate_limit import RateLimiter
from tests.oidc_issuer import Issuer


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_the_limit_holds_per_subject_in_each_second() -> None:
    clock = Clock()
    limiter = RateLimiter(20, clock)
    assert all(limiter.allow("a") for _ in range(20))
    assert not limiter.allow("a")
    assert limiter.allow("b")
    clock.now = 1000.99
    assert not limiter.allow("a")
    clock.now = 1001.0
    assert limiter.allow("a")


def test_a_limit_below_one_is_refused() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        RateLimiter(0)


@pytest.fixture
def issuer() -> Issuer:
    return Issuer()


@pytest.fixture
def client(app: FastAPI, issuer: Issuer) -> Iterator[TestClient]:
    validator = issuer.validator()
    app.dependency_overrides[get_validator] = lambda: validator
    app.state.rate_limiter = RateLimiter(20, Clock())  # one second that never ends
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def bearer(issuer: Issuer, subject: str) -> dict[str, str]:
    return issuer.bearer(**{issuer.profile.subject: subject, issuer.profile.roles: ["RecipeCard.Writer"]})


def test_the_21st_request_in_a_second_gets_429_and_another_consumer_does_not(
    client: TestClient, issuer: Issuer
) -> None:
    # An empty body is refused with 422 after the limit is counted: no rendering, no database.
    first = bearer(issuer, "formula-maker")
    for _ in range(20):
        assert client.post("/v1/recipe-cards", json={}, headers=first).status_code == 422
    limited = client.post("/v1/recipe-cards", json={}, headers=first)
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "1"
    assert limited.headers["content-type"].startswith("application/problem+json")
    assert client.post("/v1/recipe-cards", json={}, headers=bearer(issuer, "blade-maker")).status_code == 422


def test_probes_and_refused_tokens_are_not_limited(client: TestClient) -> None:
    client.app.state.rate_limiter = RateLimiter(1, Clock())  # type: ignore[attr-defined]
    for _ in range(3):
        assert client.get("/health").status_code == 200
        assert client.post("/v1/recipe-cards", json={}).status_code == 401


def test_reads_count_against_the_same_limit(client: TestClient, issuer: Issuer) -> None:
    # A reportId that is not a UUID is refused with 422 after the limit is counted: no database.
    reader = issuer.bearer(
        **{issuer.profile.subject: "formula-maker", issuer.profile.roles: ["Report.Reader"]}
    )
    for path in ["/v1/reports/not-a-uuid"] * 10 + ["/v1/reports/not-a-uuid/file"] * 10:
        assert client.get(path, headers=reader).status_code == 422
    for path in ["/v1/reports/not-a-uuid", "/v1/reports/not-a-uuid/file"]:
        limited = client.get(path, headers=reader)
        assert limited.status_code == 429
        assert limited.headers["Retry-After"] == "1"
