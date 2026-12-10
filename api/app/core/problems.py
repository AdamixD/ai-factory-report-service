"""RFC 9457 Problem Details for every error response (GR-ERR-003, GR-ERR-004).

Every error is `application/problem+json` with `type`, `title` and `status`. A 422 adds
`errors[]` (one entry per invalid field, with a stable `code`); a 5xx carries only `type`,
`title`, `status` and `trace_id`, and the details go to the log.

A body that is not well-formed JSON gets one status, `MALFORMED_BODY_STATUS`; a body over the
request body limit gets a 413 problem (`BodyLimit`, core T-30).
"""

from __future__ import annotations

import logging
from http import HTTPStatus
from typing import Any, Final, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import DBAPIError
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.body_limit import RequestBodyLimitMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.db import sqlstate
from app.core.logging import trace_id_var

MEDIA_TYPE = "application/problem+json"
logger = logging.getLogger(__name__)


class ProblemError(BaseModel):
    """One invalid field of a 422 problem."""

    model_config = ConfigDict(title="ProblemError")
    pointer: str
    code: str
    detail: str


class Problem(BaseModel):
    """RFC 9457 Problem Details as every error response carries it (the canon's `Problem`)."""

    model_config = ConfigDict(title="Problem")
    type: str
    title: str
    status: int
    detail: str | None = None
    code: str | None = None
    errors: list[ProblemError] | None = None
    trace_id: str | None = None


def problem_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """`responses=` of a route: each status as `application/problem+json` with `Problem` (ADR-0050).

    Declare every error status the canon lists for the operation, 422 included, so the
    exported schema matches the canon: `@router.get(..., responses=problem_responses(404, 422))`.
    """
    return {
        status: {
            "description": HTTPStatus(status).phrase,
            "content": {MEDIA_TYPE: {"schema": {"$ref": "#/components/schemas/Problem"}}},
        }
        for status in statuses
    }


class DomainError(Exception):
    """A rule of the domain refused the request; maps to a 4xx problem with a stable code."""

    status = HTTPStatus.CONFLICT
    headers: dict[str, str] | None = None
    """Response headers of the problem, such as Retry-After."""

    def __init__(self, code: str, detail: str, status: HTTPStatus | None = None) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        if status is not None:
            self.status = status


def problem(status: int, *, detail: str | None = None, **extra: object) -> JSONResponse:
    phrase = HTTPStatus(status).phrase
    body: dict[str, Any] = {"type": "about:blank", "title": phrase, "status": status}
    if status >= 500:
        body["trace_id"] = trace_id_var.get()
    else:
        if detail is not None:
            body["detail"] = detail
        body.update(extra)
    return JSONResponse(body, status_code=status, media_type=MEDIA_TYPE)


# The status of a body that is not well-formed JSON (a syntax error, bytes that are not UTF-8): 422
# by default; 400 only when the product's canon declares 400 for it (af-derive-model's contract
# rules). Change this constant, never the rule tests: they read it.
MALFORMED_BODY_STATUS: Literal[400, 422] = 422

# FastAPI answers a body it cannot decode with this 400; like a JSON syntax error, it is a
# malformed body.
UNPARSABLE_BODY = "There was an error parsing the body"
JSON_INVALID: Final = "json_invalid"


def malformed_body() -> JSONResponse:
    """The one answer to a body that is not well-formed JSON (core T-30, #317)."""
    errors = [{"pointer": "", "code": JSON_INVALID, "detail": "The body is not valid JSON."}]
    return problem(MALFORMED_BODY_STATUS, detail="The request is not valid.", errors=errors)


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    if exc.status_code == HTTPStatus.BAD_REQUEST and exc.detail == UNPARSABLE_BODY:
        return malformed_body()
    detail = exc.detail if isinstance(exc.detail, str) else None
    response = problem(exc.status_code, detail=detail)
    for name, value in (exc.headers or {}).items():
        response.headers[name] = value
    return response


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    if any(error["type"] == JSON_INVALID for error in exc.errors()):
        return malformed_body()
    errors = [
        {
            "pointer": "/" + "/".join(str(part) for part in error["loc"][1:]),
            "code": error["type"],
            "detail": error["msg"],
        }
        for error in exc.errors()
    ]
    return problem(422, detail="The request is not valid.", errors=errors)


async def _domain_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DomainError)
    response = problem(int(exc.status), detail=exc.detail, code=exc.code)
    for name, value in (exc.headers or {}).items():
        response.headers[name] = value
    return response


# PostgreSQL refuses a NUL character in text (SQLSTATE 22021, "invalid byte sequence"): the
# request carried it, so it is an invalid request, not a server error (found by gate 3).
INVALID_TEXT = ("22021", "22P05")
"""22021 in a text column; 22P05 ("untranslatable character") in a jsonb value, such as a report's input."""


async def _data_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DBAPIError)
    if sqlstate(exc) in INVALID_TEXT:
        errors = [{"pointer": "", "code": "text_invalid", "detail": "Text must not contain a NUL character."}]
        return problem(422, detail="The request is not valid.", errors=errors)
    logger.error("unhandled_error", exc_info=exc)
    return problem(500)


def body_too_large(exc: BaseException) -> bool:
    """Whether `exc` is a body limit's 413, also inside an exception group of one (core #370).

    An endpoint that reads the raw body (`request.body()`, `request.stream()`) gets the limit's
    `HTTPException` through `BaseHTTPMiddleware`, which wraps it in an exception group; FastAPI
    unwraps that only for body parameters, so the group would otherwise become a 500.
    """
    while isinstance(exc, BaseExceptionGroup) and len(exc.exceptions) == 1:
        exc = exc.exceptions[0]
    return isinstance(exc, StarletteHTTPException) and exc.status_code == HTTPStatus.CONTENT_TOO_LARGE


async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
    if body_too_large(exc):
        return problem(HTTPStatus.CONTENT_TOO_LARGE)
    logger.error("unhandled_error", exc_info=exc)
    return problem(500)


class BodyLimit:
    """The application's request body limit; every 413 beneath it is a problem (GR-ERR-003, core T-30).

    `create_app` installs it with `Settings.max_body_size` (`MAX_BODY_SIZE`). It runs Starlette's
    limiter itself, because FastAPI's own `FastAPI(max_body_size=...)` limiter sits outside every
    middleware and answers a declared oversize body with plain text. A 413 that is not a problem
    document (from this limit or a router's or an operation's `max_body_size`) becomes one before
    any byte reaches the client. A server or proxy in front may only have a higher limit.
    """

    def __init__(self, app: ASGIApp, max_body_size: int) -> None:
        self.app = RequestBodyLimitMiddleware(app, max_body_size=max_body_size)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        replaced = False

        async def send_problem(message: Message) -> None:
            nonlocal replaced
            if replaced:
                return  # the plain-text body of the replaced response
            if message["type"] == "http.response.start" and message["status"] == HTTPStatus.CONTENT_TOO_LARGE:
                content_type = Headers(raw=message.get("headers", [])).get("content-type", "")
                if content_type.split(";")[0].strip() != MEDIA_TYPE:
                    replaced = True
                    await problem(HTTPStatus.CONTENT_TOO_LARGE)(scope, receive, send)
                    return
            await send(message)

        await self.app(scope, receive, send_problem)


def problem_schemas() -> dict[str, Any]:
    """`Problem` and `ProblemError` as components of the exported schema (`create_app`)."""
    schema = Problem.model_json_schema(ref_template="#/components/schemas/{model}")
    nested: dict[str, Any] = schema.pop("$defs", {})
    return {**nested, "Problem": schema}


def install(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(DomainError, _domain_error)
    app.add_exception_handler(DBAPIError, _data_error)
    app.add_exception_handler(Exception, _unexpected)
