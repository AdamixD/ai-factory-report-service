"""The request limit per consumer (NFR-02): the product's module, not core's.

Every `/v1` call counts against the token's subject in a fixed one-second window held in the
memory of this instance (one instance until the platform, E5; a shared counter store comes with
it). Over the limit the call gets a 429 problem with `Retry-After: 1`. The probes `/health` and
`/ready` sit outside `/v1`, so they are never limited; a call without a valid token is refused
with 401 before it is counted.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable
from http import HTTPStatus
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request

from app.core.auth import Principal, current_principal
from app.core.problems import problem_responses

logger = logging.getLogger(__name__)

RETRY_AFTER_SECONDS = 1


def limited_response() -> dict[int | str, dict[str, Any]]:
    """`responses=` entry of an operation's 429: the problem and its `Retry-After` (the canon's TooManyRequests)."""
    responses = problem_responses(HTTPStatus.TOO_MANY_REQUESTS)
    responses[HTTPStatus.TOO_MANY_REQUESTS]["headers"] = {
        "Retry-After": {
            "description": "Seconds to wait before the next request.",
            "schema": {"type": "integer", "minimum": 1},
        }
    }
    return responses


class RateLimiter:
    """At most `limit` calls per subject in each whole second of `clock` (a fixed window)."""

    def __init__(self, limit: int, clock: Callable[[], float] = time.monotonic) -> None:
        if limit < 1:
            raise ValueError("the request limit is at least 1 per second")
        self.limit = limit
        self.clock = clock
        self._lock = threading.Lock()
        self._window = -1
        self._counts: dict[str, int] = {}

    def allow(self, subject: str) -> bool:
        """Count one call of `subject`; False when it is over the limit of the current window."""
        window = math.floor(self.clock())
        with self._lock:
            if window != self._window:
                self._window = window
                self._counts = {}
            count = self._counts.get(subject, 0) + 1
            self._counts[subject] = count
        return count <= self.limit


def rate_limit(request: Request, principal: Annotated[Principal, Depends(current_principal)]) -> None:
    """FastAPI dependency of the `/v1` router: refuse a call over the consumer's limit (NFR-02)."""
    limiter: RateLimiter = request.app.state.rate_limiter
    if not limiter.allow(principal.subject):
        logger.info("rate_limited", extra={"limit": limiter.limit})
        raise HTTPException(
            status_code=HTTPStatus.TOO_MANY_REQUESTS,
            detail=f"More than {limiter.limit} requests per second.",
            headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
        )
