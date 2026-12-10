"""Application factory: `uvicorn app.main:app` (development: `--reload --port 8000`)."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.routing import APIRoute

from app.core import auth, problems, readiness
from app.core.logging import configure_logging, trace_id_from, trace_id_var
from app.core.settings import get_settings
from app.routes import v1

logger = logging.getLogger(__name__)


def operation_id(route: APIRoute) -> str:
    """`operationId` is the endpoint function's name, as in the canon (ADR-0050)."""
    return route.name


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)
    app = FastAPI(
        title=settings.service_name,
        separate_input_output_schemas=False,
        generate_unique_id_function=operation_id,
    )
    problems.install(app)
    # Calls per second per consumer, counted in the database every replica shares (NFR-02, ADR-0003).
    app.state.rate_limit_per_second = settings.rate_limit_per_second
    auth.configure(app)  # refuses a missing or forbidden OIDC configuration (GR-AUTH-005)

    @app.middleware("http")
    async def trace(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        token = trace_id_var.set(trace_id_from(request.headers.get("traceparent")))
        try:
            return await call_next(request)
        except Exception as exc:
            if problems.body_too_large(exc):  # a raw read over the body limit (core #370)
                return problems.problem(HTTPStatus.CONTENT_TOO_LARGE)
            # Inside the trace, so the log entry and the 500 problem carry the trace_id (GR-ERR-004).
            logger.exception("unhandled_error")
            return problems.problem(500)
        finally:
            trace_id_var.reset(token)

    @app.get("/health", include_in_schema=False)
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(readiness.router)  # GET /ready: the database and its migrations (core US-26)

    # Outermost of the application's middleware; FastAPI(...) itself takes no max_body_size (core T-30).
    app.add_middleware(problems.BodyLimit, max_body_size=settings.max_body_size)

    app.include_router(v1)
    build_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        """The exported schema with the `Problem` components the error responses refer to."""
        if app.openapi_schema is None:
            schema = build_openapi()
            schema.setdefault("components", {}).setdefault("schemas", {}).update(problems.problem_schemas())
            app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]
    return app


app = create_app()
