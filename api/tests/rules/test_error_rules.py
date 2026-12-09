"""GR-ERR-003 and GR-ERR-004: every error response is RFC 9457 Problem Details.

A body that is not well-formed JSON gets `MALFORMED_BODY_STATUS` (422, or 400 when the canon
declares it: change the constant, not these tests). An oversize body gets a 413 problem whatever
the limit and whether its size is declared or streamed (core T-30).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator
from http import HTTPStatus

import httpx2
import pytest
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core import problems
from app.core.problems import MALFORMED_BODY_STATUS, MEDIA_TYPE, BodyLimit, DomainError
from app.core.settings import get_settings


class Probe(BaseModel):
    quantity: int


def routes(app: FastAPI) -> None:
    @app.get("/probe/missing")
    def missing() -> None:
        raise HTTPException(status_code=404, detail="No such probe.")

    @app.post("/probe/validated")
    def validated(body: Probe) -> Probe:
        return body

    @app.post("/probe/small", max_body_size=32)
    def small(body: Probe) -> Probe:
        return body

    @app.post("/probe/raw")
    async def raw(request: Request) -> dict[str, int]:
        return {"bytes": len(await request.body())}

    @app.post("/probe/stream")
    async def stream(request: Request) -> dict[str, int]:
        return {"bytes": sum([len(chunk) async for chunk in request.stream()])}

    @app.get("/probe/domain")
    def domain() -> None:
        raise DomainError("probe-duplicate", "A probe with this name exists.")

    @app.get("/probe/crash")
    def crash() -> None:
        raise RuntimeError("database password is hunter2")


def problem_violations(content_type: str, body: object, status: int) -> list[str]:
    """What makes an error response not RFC 9457 Problem Details (GR-ERR-003)."""
    found = []
    if content_type != MEDIA_TYPE:
        found.append(f"content type {content_type}")
    if not isinstance(body, dict):
        return [*found, "body is not an object"]
    found += [f"no {key}" for key in ("type", "title", "status") if key not in body]
    if body.get("status") not in (None, status):
        found.append("status differs from the response")
    return found


def server_error_violations(body: dict[str, object]) -> list[str]:
    """Fields a 5xx body must not carry (GR-ERR-004)."""
    return sorted(set(body) - {"type", "title", "status", "trace_id"})


def problem(response_json: dict[str, object], status: int) -> None:
    assert problem_violations(MEDIA_TYPE, response_json, status) == []
    assert response_json["title"] == HTTPStatus(status).phrase


def test_GR_ERR_003_a_response_that_is_not_a_problem_is_caught() -> None:
    assert problem_violations("application/json", {"error": "duplicate"}, 409) == [
        "content type application/json",
        "no type",
        "no title",
        "no status",
    ]
    assert (
        problem_violations(MEDIA_TYPE, {"type": "about:blank", "title": "Conflict", "status": 409}, 409) == []
    )


def test_GR_ERR_004_details_in_a_5xx_body_are_caught() -> None:
    body = {"type": "about:blank", "title": "Internal Server Error", "status": 500, "detail": "db down"}
    assert server_error_violations(body) == ["detail"]


def test_GR_ERR_003_4xx_responses_are_problem_details(app: FastAPI, client: TestClient) -> None:
    routes(app)
    for method, path, body, status in [
        ("GET", "/probe/missing", None, 404),
        ("GET", "/no/such/path", None, 404),
        ("POST", "/probe/validated", {"quantity": "many"}, 422),
        ("GET", "/probe/domain", None, 409),
    ]:
        response = client.request(method, path, json=body)
        assert response.status_code == status, path
        assert response.headers["content-type"] == MEDIA_TYPE, path
        problem(response.json(), status)


def test_GR_ERR_003_422_names_each_invalid_field_with_a_code(app: FastAPI, client: TestClient) -> None:
    routes(app)
    errors = client.post("/probe/validated", json={"quantity": "many"}).json()["errors"]
    assert errors == [{"pointer": "/quantity", "code": "int_parsing", "detail": errors[0]["detail"]}]


MALFORMED = (b"\x00\xff", b"{not json", b'{"quantity": 1,}')
JSON = {"content-type": "application/json"}


def malformed_answers(client: TestClient) -> list[tuple[int, str, object]]:
    answers = []
    for content in MALFORMED:
        response = client.post("/probe/validated", content=content, headers=JSON)
        answers.append((response.status_code, response.headers["content-type"], response.json()["errors"]))
    return answers


MALFORMED_ERRORS = [{"pointer": "", "code": "json_invalid", "detail": "The body is not valid JSON."}]


def test_GR_ERR_003_a_body_that_is_not_well_formed_json_is_one_status(
    app: FastAPI, client: TestClient
) -> None:
    routes(app)
    assert MALFORMED_BODY_STATUS in (400, 422)
    expected = [(MALFORMED_BODY_STATUS, MEDIA_TYPE, MALFORMED_ERRORS)] * len(MALFORMED)
    assert malformed_answers(client) == expected


def test_GR_ERR_003_the_malformed_body_status_follows_the_constant(
    app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes(app)
    for status in (400, 422):
        monkeypatch.setattr(problems, "MALFORMED_BODY_STATUS", status)
        assert malformed_answers(client) == [(status, MEDIA_TYPE, MALFORMED_ERRORS)] * len(MALFORMED)
        # A well-formed body that fails validation stays a 422, whatever the constant.
        assert client.post("/probe/validated", json={"quantity": "many"}).status_code == 422


@pytest.fixture
def limited(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """The application with `MAX_BODY_SIZE=64`."""
    from app.main import create_app

    monkeypatch.setenv("MAX_BODY_SIZE", "64")
    get_settings.cache_clear()
    try:
        app = create_app()
        routes(app)
        with TestClient(app, raise_server_exceptions=False) as test_client:
            yield test_client
    finally:
        get_settings.cache_clear()


def body_of(size: int) -> bytes:
    """A valid `Probe` body of exactly `size` bytes."""
    head = b'{"quantity": 1'
    return head + b" " * (size - len(head) - 1) + b"}"


def too_large(response: httpx2.Response) -> None:
    assert response.status_code == 413, response.text
    assert response.headers["content-type"] == MEDIA_TYPE
    problem(response.json(), 413)


def test_GR_ERR_003_a_declared_oversize_body_is_a_413_problem(limited: TestClient) -> None:
    too_large(limited.post("/probe/validated", content=body_of(65), headers=JSON))


def test_GR_ERR_003_a_streamed_oversize_body_is_a_413_problem(limited: TestClient) -> None:
    too_large(limited.post("/probe/validated", content=iter([body_of(40), body_of(40)]), headers=JSON))


@pytest.mark.parametrize("path", ["/probe/raw", "/probe/stream"])
def test_GR_ERR_003_a_raw_read_over_the_limit_is_a_413_problem(limited: TestClient, path: str) -> None:
    """An endpoint that reads the body itself, declared or streamed (core #370)."""
    too_large(limited.post(path, content=body_of(65), headers=JSON))
    too_large(limited.post(path, content=iter([body_of(40), body_of(40)]), headers=JSON))
    assert limited.post(path, content=body_of(64), headers=JSON).json() == {"bytes": 64}


def test_GR_ERR_003_the_unexpected_error_handler_answers_a_wrapped_413_with_the_problem() -> None:
    """Without the `trace` middleware, the exception group reaches `_unexpected` (core #370)."""
    app = FastAPI()
    problems.install(app)

    @app.middleware("http")
    async def passing(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        return await call_next(request)  # a BaseHTTPMiddleware that wraps, as `trace` does

    @app.post("/probe/raw")
    async def raw(request: Request) -> dict[str, int]:
        return {"bytes": len(await request.body())}

    app.add_middleware(BodyLimit, max_body_size=64)
    with TestClient(app, raise_server_exceptions=False) as client:
        too_large(client.post("/probe/raw", content=iter([body_of(40), body_of(40)]), headers=JSON))


def test_GR_ERR_003_an_operation_limit_is_a_413_problem(limited: TestClient) -> None:
    too_large(limited.post("/probe/small", content=body_of(40), headers=JSON))
    assert limited.post("/probe/small", content=body_of(32), headers=JSON).status_code == 200


def test_GR_ERR_003_a_body_within_the_limit_is_handled(limited: TestClient) -> None:
    response = limited.post("/probe/validated", content=body_of(64), headers=JSON)
    assert response.status_code == 200
    assert response.json() == {"quantity": 1}


def test_GR_ERR_003_the_body_limit_is_the_applications(app: FastAPI) -> None:
    """The limit is `MAX_BODY_SIZE` in `BodyLimit`, never `FastAPI(max_body_size=...)`.

    FastAPI's own app-level limiter answers a declared oversize body with plain text outside every
    middleware, so its 413 cannot become a problem document (core T-30). A server or proxy in front
    of the application may only have a higher limit.
    """
    assert app.max_body_size is None, "set the limit with MAX_BODY_SIZE, not FastAPI(max_body_size=...)"
    limits = [kwargs["max_body_size"] for cls, _, kwargs in app.user_middleware if cls is BodyLimit]
    assert limits == [get_settings().max_body_size]


def test_GR_ERR_004_a_5xx_body_has_only_type_title_status_and_trace_id(
    app: FastAPI, client: TestClient
) -> None:
    routes(app)
    response = client.get("/probe/crash")
    assert response.status_code == 500
    assert response.headers["content-type"] == MEDIA_TYPE
    body = response.json()
    assert set(body) == {"type", "title", "status", "trace_id"}
    assert server_error_violations(body) == []
    assert "hunter2" not in response.text
