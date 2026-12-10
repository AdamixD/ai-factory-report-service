"""Record timeouts and apply report retention (FR-24, FR-25, BR-08, BR-15): one run of the purge,
as the system user.

Records every report still queued or generating past its time bound as failed with a timeout and
deletes its input (logging its end, NFR-13), marks every report past its expiry as expired and
deletes its file, deletes every report one year past its expiry or its failure, and deletes the
request limit's counts older than a minute (NFR-02, ADR-0003). A second run at the same time
changes nothing, so the platform's scheduler may run it as often as it likes (E5 schedules it;
until then it runs by hand). Reads never depend on it: they compute a report's state from the time
(`app.reports.retention`), and the request limit counts only the current second. It logs one JSON
entry, `reports_purged` with the counts, or `reports_purge_failed` with the exception; a failure
exits 1. The database comes from `Settings` (`DB_*`).

Usage: uv run python -m scripts.purge_reports   (exit 0 = retention applied)
"""

from __future__ import annotations

import logging
import sys
from datetime import UTC, datetime

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from app.core.audit import system_session
from app.core.db import database_url
from app.core.logging import configure_logging
from app.core.settings import get_settings
from app.reports.service import purge

logger = logging.getLogger(__name__)


def run(url: URL, now: datetime | None = None) -> int:
    """Purge the database at `url` at `now` (default: the current time); 0 on success, 1 on failure."""
    engine = create_engine(url)
    try:
        with Session(engine) as session:
            system_session(session)
            purge(session, now or datetime.now(UTC))
            session.commit()
        return 0
    except Exception:  # every failure of the run is logged and ends it with exit 1
        logger.exception("reports_purge_failed")
        return 1
    finally:
        engine.dispose()


def main() -> int:
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)
    return run(database_url(settings))


if __name__ == "__main__":
    sys.exit(main())
