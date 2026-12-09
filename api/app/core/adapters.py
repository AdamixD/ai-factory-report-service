"""Fail-fast source adapters (ADR-0039): validate incoming data, never coerce it silently.

An adapter for an upstream or a file declares the Pydantic type it accepts; a payload that
does not match is logged by the logging policy and rejected.
"""

from __future__ import annotations

import logging

from pydantic import BaseModel, ConfigDict, ValidationError

logger = logging.getLogger(__name__)


class SourceRecord(BaseModel):
    """Base of a source's record type: strict types, unknown fields refused."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class SourceRejected(Exception):
    def __init__(self, source: str, errors: int) -> None:
        super().__init__(f"{source}: payload rejected ({errors} error(s))")
        self.source = source
        self.errors = errors


def parse_source[T: SourceRecord](source: str, record_type: type[T], payload: object) -> T:
    try:
        return record_type.model_validate(payload)
    except ValidationError as exc:
        logger.warning(
            "source_payload_rejected",
            extra={"source": source, "errors": [{"loc": e["loc"], "type": e["type"]} for e in exc.errors()]},
        )
        raise SourceRejected(source, exc.error_count()) from exc
