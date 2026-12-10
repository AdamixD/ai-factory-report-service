"""The request limit per consumer (NFR-02): the product's module, not core's.

Every `/v1` call counts against the token's subject in a fixed window of one whole second of the
database clock, in the table `request_cnt` that every API replica shares (ADR-0003): one atomic
upsert per call, committed before the operation runs, so a call refused or failing later still
counts. Over the limit (`RATE_LIMIT_PER_SECOND`, kept in `app.state.rate_limit_per_second`) the call
gets a 429 problem with `Retry-After: 1`. If the database cannot count, the call fails like any call
that needs it (a 500 problem): there is no path that lets calls through uncounted. The probes
`/health` and `/ready` sit outside `/v1`, so they are never limited; a call without a valid token is
refused with 401 before it is counted. The purge deletes counts older than a minute.
"""

from __future__ import annotations

import logging
from http import HTTPStatus
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.auth import Principal, current_principal
from app.core.db import get_session
from app.core.problems import problem_responses
from app.request_limit.repository import count_call, system_user_key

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


def rate_limit(
    request: Request,
    principal: Annotated[Principal, Depends(current_principal)],
    session: Annotated[Session, Depends(get_session)],
) -> None:
    """FastAPI dependency of the `/v1` router: count the call, refuse it over the consumer's limit.

    The session is the request's own (FastAPI gives the operation the same one); committing here
    ends a transaction that holds only the count, and the operation starts its own. The system user,
    who creates the counts, is resolved once per application (NFR-02, ADR-0003)."""
    limit: int = request.app.state.rate_limit_per_second
    creator: int | None = getattr(request.app.state, "system_user_key", None)
    if creator is None:
        creator = request.app.state.system_user_key = system_user_key(session)
    count = count_call(session, principal.subject, creator)
    session.commit()
    if count > limit:
        logger.info("rate_limited", extra={"limit": limit})
        raise HTTPException(
            status_code=HTTPStatus.TOO_MANY_REQUESTS,
            detail=f"More than {limit} requests per second.",
            headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
        )
