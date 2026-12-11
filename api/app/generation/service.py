"""One step of the render worker (US-06, ADR-0002): record timeouts, take one queued report,
render it, record the outcome.

Each step runs as the system user in its own transactions: the claim commits the report as
generating before rendering starts, so a crash leaves it generating until its bound fails it
(US-06 Q3: no retry). The outcome commits in one transaction with the deletion of the input
(NFR-11). Every log entry of a report's rendering carries the trace ID of the request that accepted
it (NFR-12), and the end of each report logs `report_generation_finished` with its queue time and
generation time (NFR-13), as does each report recorded failed with a timeout. No entry carries the
input or the file; a rendering error is logged by its exception type only, as its message could
quote the input.

The file goes to Azure Blob Storage (T-03) after the size check and before the outcome transaction,
so no row ever names a blob that was not written and no row lock is held over the upload. A failed
upload fails the report with `generation_failed`, without a retry (T-03 Q2); a blob the outcome
transaction does not record (the report left the generating state, passed its bound, or the commit
failed) is deleted again.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.bills_of_materials import service as bills_of_materials
from app.core.audit import system_session
from app.core.blob import BlobStore, BlobStoreError, blob_store
from app.core.logging import trace_id_var
from app.limits import REPORT_FILE_LIMIT
from app.recipe_cards import service as recipe_cards
from app.reports import repository
from app.reports.creation import (
    MEDIA_TYPES,
    Rendered,
    blob_name,
    log_finished,
    log_timeouts,
    make_available,
    make_failed,
)
from app.reports.repository import Claimed
from app.reports.retention import FILE_TOO_LARGE, GENERATION_FAILED, GENERATION_TIMEOUT, deadline

logger = logging.getLogger(__name__)

Renderer = Callable[[dict[str, Any], int, datetime], Rendered]

RENDERERS: dict[str, Renderer] = {
    recipe_cards.REPORT_TYPE: recipe_cards.render,
    bills_of_materials.REPORT_TYPE: bills_of_materials.render,
}
"""The renderer of each report type: its stored input, template version and generation time."""


class Outcome(StrEnum):
    IDLE = "idle"
    AVAILABLE = "available"
    FAILED = "failed"
    SKIPPED = "skipped"


def now_utc() -> datetime:
    return datetime.now(UTC)


def step(
    sessions: sessionmaker[Session],
    clock: Callable[[], datetime] = now_utc,
    *,
    store: BlobStore | None = None,
) -> Outcome:
    """Record timeouts, then render the oldest queued report if there is one; its file goes to `store`
    (default: the process's store of report files)."""
    store = store or blob_store()
    with sessions() as session:
        system_session(session)
        timed_out = repository.record_timeouts(session, clock())
        session.commit()
    log_timeouts(timed_out)
    with sessions() as session:
        system_session(session)
        claimed = repository.claim_next(session, clock())
        session.commit()
    if claimed is None:
        return Outcome.IDLE
    token = trace_id_var.set(claimed.trace_id)
    try:
        return _render(sessions, clock, store, claimed)
    except Exception as exc:  # logged under the report's trace ID, then the worker logs the step
        logger.warning(
            "report_generation_aborted",
            extra={"report_uid": str(claimed.report_uid), "error_type": type(exc).__name__},
        )
        raise
    finally:
        trace_id_var.reset(token)


class RenderingError(Exception):
    """A renderer failed; carries only the type of the original error, never its message."""

    def __init__(self, error_type: str) -> None:
        super().__init__(error_type)
        self.error_type = error_type


def _rendered(claimed: Claimed, started_at: datetime) -> Rendered:
    """The rendered file of `claimed` with its recorded template version."""
    try:
        return RENDERERS[claimed.report_type_code](
            claimed.input_json, int(claimed.template_version_num), started_at
        )
    except Exception as exc:  # any error of a renderer fails the report (FR-25); the message may quote input
        raise RenderingError(type(exc).__name__) from exc


def _stored(store: BlobStore, claimed: Claimed, rendered: Rendered) -> str | None:
    """Store the file as its blob; its name, or None when the store failed (logged by the error's
    type only, T-03 Q2)."""
    name = blob_name(str(claimed.report_uid), claimed.format_code)
    try:
        store.put(name, rendered.content, MEDIA_TYPES[claimed.format_code])
    except BlobStoreError as exc:  # any error of the store fails the report (FR-25)
        logger.warning(
            "report_file_store_error",
            extra={"report_uid": str(claimed.report_uid), "error_type": type(exc).__name__},
        )
        return None
    return name


def _discard(store: BlobStore, claimed: Claimed, name: str) -> None:
    """Delete a stored blob that no row records; a failure leaves an orphan that nothing reads and the
    platform's lifecycle rule removes (T-05)."""
    try:
        store.delete(name)
    except BlobStoreError as exc:  # logged, not raised: the report's outcome is already decided
        logger.warning(
            "report_file_discard_error",
            extra={"report_uid": str(claimed.report_uid), "error_type": type(exc).__name__},
        )


def _render(
    sessions: sessionmaker[Session], clock: Callable[[], datetime], store: BlobStore, claimed: Claimed
) -> Outcome:
    started_at = clock()
    started = time.perf_counter()
    logger.info("report_generation_started", extra={"report_uid": str(claimed.report_uid)})
    rendered: Rendered | None = None
    error_code: str | None = None
    try:
        rendered = _rendered(claimed, started_at)
    except RenderingError as error:
        logger.warning(
            "report_rendering_error",
            extra={"report_uid": str(claimed.report_uid), "error_type": error.error_type},
        )
        error_code = GENERATION_FAILED
    if rendered is not None and len(rendered.content) > REPORT_FILE_LIMIT:
        error_code = FILE_TOO_LARGE
    stored_as: str | None = None
    if error_code is None and rendered is not None:
        stored_as = _stored(store, claimed, rendered)
        if stored_as is None:
            error_code = GENERATION_FAILED
    generation_ms = round((time.perf_counter() - started) * 1000)
    finished_at = clock()
    recorded = False
    try:
        with sessions() as session:
            system_session(session)
            report = repository.lock_generating(session, claimed.report_key)
            if report is None:  # past its bound, the purge or another worker recorded and logged its end
                session.commit()
                logger.info("report_generation_discarded", extra={"report_uid": str(claimed.report_uid)})
                return Outcome.SKIPPED
            if finished_at >= deadline(claimed.acceptance_ts):
                error_code = GENERATION_TIMEOUT
            if error_code is None and rendered is not None and stored_as is not None:
                make_available(report, rendered, stored_as, started_at, finished_at)
                outcome = Outcome.AVAILABLE
            else:
                error_code = error_code or GENERATION_FAILED
                failed_at = (
                    deadline(claimed.acceptance_ts) if error_code == GENERATION_TIMEOUT else finished_at
                )
                make_failed(report, error_code, failed_at)
                outcome = Outcome.FAILED
            session.flush()
            repository.delete_input(session, [claimed.report_key])
            session.commit()
            recorded = outcome is Outcome.AVAILABLE
    finally:
        if stored_as is not None and not recorded:  # no row names the blob (FR-004 of T-03)
            _discard(store, claimed, stored_as)
    log_finished(
        report_uid=str(claimed.report_uid),
        report_type_code=claimed.report_type_code,
        consumer=claimed.owner_subject,
        outcome=outcome.value,
        error_code=error_code,
        queue_ms=round((started_at - claimed.acceptance_ts).total_seconds() * 1000),
        generation_ms=generation_ms,
        page_cnt=rendered.page_cnt if rendered is not None and outcome is Outcome.AVAILABLE else None,
    )
    return outcome
