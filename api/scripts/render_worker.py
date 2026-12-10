"""Render queued reports (US-06, ADR-0002): the worker process next to the API, as the system user.

Each step records the reports past their time bound as failed, then takes the oldest queued report,
renders it and records it available or failed (`app.generation.service`). When a step finds nothing
to render the worker sleeps a second. SIGTERM or SIGINT stops it after the current report, so a
deployment's graceful shutdown never cuts a rendering short. A failing step is logged
(`render_worker_step_failed`) and the worker goes on; its report fails at its bound. JSON logs, the
database from `Settings` (`DB_*`), the same image as the API: `python -m scripts.render_worker`.

Usage: uv run python -m scripts.render_worker [--once]   (exit 0 once stopped or after one step)
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
from collections.abc import Sequence

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import database_url
from app.core.logging import configure_logging
from app.core.settings import get_settings
from app.generation.service import Outcome, step

logger = logging.getLogger(__name__)

IDLE_SECONDS = 1.0
"""How long the worker waits when it found no report to render."""


def run(
    url: URL, *, once: bool = False, stop: threading.Event | None = None, idle: float = IDLE_SECONDS
) -> int:
    """Run steps against the database at `url` until `stop` is set (or one step with `once`); 0."""
    stop = stop or threading.Event()
    engine = create_engine(url, hide_parameters=True)  # an error never quotes an input or a file (NFR-11)
    sessions = sessionmaker(engine)
    logger.info("render_worker_started")
    try:
        while not stop.is_set():
            try:
                outcome = step(sessions)
            except Exception:  # a failing step is logged; its report fails at its bound
                logger.exception("render_worker_step_failed")
                outcome = Outcome.IDLE
            if once:
                break
            if outcome is Outcome.IDLE:
                stop.wait(idle)
    finally:
        engine.dispose()
        logger.info("render_worker_stopped")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render queued reports until stopped.")
    parser.add_argument("--once", action="store_true", help="run one step and exit")
    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(settings.service_name, settings.log_level)
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())
    return run(database_url(settings), once=args.once, stop=stop)


if __name__ == "__main__":
    sys.exit(main())
