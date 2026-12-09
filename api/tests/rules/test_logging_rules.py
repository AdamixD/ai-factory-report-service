"""GR-LOG-001 and GR-LOG-003: the format and the redaction of log entries."""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path

import jsonschema
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.logging import REDACTED, JsonFormatter, trace_id_var

# A copy of ai-factory-core policies/logging/log-entry.schema.json (core keeps them equal).
SCHEMA = json.loads((Path(__file__).parent / "log-entry.schema.json").read_text(encoding="utf-8"))


def entry(message: str, **extra: object) -> dict[str, object]:
    record = logging.LogRecord("app.test", logging.INFO, __file__, 1, message, None, None)
    record.__dict__.update(extra)
    value: dict[str, object] = json.loads(JsonFormatter("api").format(record))
    return value


def validate(value: dict[str, object]) -> None:
    jsonschema.validate(value, SCHEMA, format_checker=jsonschema.FormatChecker())


def test_GR_LOG_001_entry_matches_the_schema_outside_a_request() -> None:
    value = entry("order_created", order_id=7)
    validate(value)
    assert value["trace_id"] is None
    assert value["order_id"] == 7


def test_GR_LOG_001_entry_matches_the_schema_inside_a_request() -> None:
    token = trace_id_var.set("4bf92f3577b34da6a3ce929d0e0e4736")
    try:
        value = entry("order_created")
    finally:
        trace_id_var.reset(token)
    validate(value)
    assert value["trace_id"] == "4bf92f3577b34da6a3ce929d0e0e4736"


@pytest.mark.parametrize(
    "broken",
    [
        {"level": "info", "service": "api", "event": "x", "trace_id": None},  # no timestamp
        {
            "timestamp": "2026-12-06T10:00:00+00:00",
            "level": "info",
            "service": "api",
            "event": "Free text",
            "trace_id": None,
        },
        {
            "timestamp": "2026-12-06T10:00:00+00:00",
            "level": "info",
            "service": "api",
            "event": "x",
        },  # no trace_id
    ],
)
def test_GR_LOG_001_an_entry_outside_the_schema_is_caught(broken: dict[str, object]) -> None:
    with pytest.raises(jsonschema.ValidationError):
        validate(broken)


def test_GR_LOG_001_free_text_of_a_library_stays_valid() -> None:
    value = entry("Started server process [42]")
    validate(value)
    assert value["event"] == "log_message"
    assert value["message"] == "Started server process [42]"


def test_GR_LOG_001_the_unhandled_error_is_logged_as_json(app: FastAPI, client: TestClient) -> None:
    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret detail")

    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(JsonFormatter("api"))
    logging.getLogger().addHandler(handler)
    try:
        response = client.get("/boom")
    finally:
        logging.getLogger().removeHandler(handler)
    lines = [json.loads(line) for line in buffer.getvalue().splitlines() if line.startswith("{")]
    errors = [line for line in lines if line["event"] == "unhandled_error"]
    assert errors, lines
    validate(errors[0])
    assert errors[0]["trace_id"]
    assert errors[0]["trace_id"] == response.json()["trace_id"]


@pytest.mark.parametrize(
    "name",
    [
        "password",
        "secret",
        "token",
        "api_key",
        "authorization",
        "cookie",
        "DB_PASSWORD",
        "refresh_token",
        "X-Api-Key",
        "Set-Cookie",
        "clientSecret",
    ],
)
def test_GR_LOG_003_sensitive_fields_are_redacted(name: str) -> None:
    value = entry("upstream_called", **{name: "s3cr3t"}, headers={name: "s3cr3t", "accept": "json"})
    assert value[name] == REDACTED
    assert value["headers"] == {name: REDACTED, "accept": "json"}
    assert "s3cr3t" not in json.dumps(value)


def test_GR_LOG_003_other_fields_stay() -> None:
    value = entry("login_failed", user="ada", token_count=2)
    assert value["user"] == "ada"
    assert value["token_count"] == 2
