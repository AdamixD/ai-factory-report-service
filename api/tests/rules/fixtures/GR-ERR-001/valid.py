import logging

logger = logging.getLogger(__name__)


def load() -> None:
    try:
        open("x")
    except OSError:
        logger.exception("load_failed")
        raise
