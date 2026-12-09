"""JSON logs (GR-LOG-001..003): one object per entry, `trace_id` per request, redaction.

Application code logs only through `logging.getLogger(__name__)` with a stable snake_case
event as the message and variable data in `extra` (GR-LOG-002, GR-LOG-004).
"""

from __future__ import annotations

import contextvars
import datetime
import json
import logging
import re
import secrets
from collections.abc import Mapping
from typing import Any

REDACTED = "[REDACTED]"
SENSITIVE = re.compile(r"(password|secret|token|api_key|apikey|authorization|cookie)$", re.IGNORECASE)
EVENT = re.compile(r"^[a-z][a-z0-9_]*$")
TRACEPARENT = re.compile(r"^[0-9a-f]{2}-(?P<trace>[0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}$")

trace_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("trace_id", default=None)

# Attributes every LogRecord has; anything else came from `extra`.
_STANDARD = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "taskName"}


def trace_id_from(traceparent: str | None) -> str:
    """The W3C trace id of an incoming `traceparent`, or a new one."""
    match = TRACEPARENT.match(traceparent or "")
    if match and match.group("trace") != "0" * 32:
        return match.group("trace")
    return secrets.token_hex(16)


def redact(value: object, key: str = "") -> object:
    """`value` with every field whose name ends in a sensitive word replaced (GR-LOG-003)."""
    if key and SENSITIVE.search(key.replace("-", "_")):
        return REDACTED
    if isinstance(value, Mapping):
        return {str(k): redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(item) for item in value]
    return value


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        entry: dict[str, Any] = {
            "timestamp": datetime.datetime.fromtimestamp(record.created, datetime.UTC).isoformat(),
            "level": record.levelname.lower(),
            "service": self.service,
            # Our code logs a snake_case event; a library's free text keeps the schema valid.
            "event": message if EVENT.match(message) else "log_message",
            "trace_id": trace_id_var.get(),
            "logger": record.name,
        }
        if entry["event"] != message:
            entry["message"] = message
        for name, value in record.__dict__.items():
            if name not in _STANDARD and name not in entry:
                entry[name] = value
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(redact(entry), default=str, ensure_ascii=False)


def configure_logging(service: str, level: str = "INFO") -> None:
    """Route every logger to one JSON handler on stderr (uvicorn's included)."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter(service))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).handlers[:] = []
        logging.getLogger(name).propagate = True
