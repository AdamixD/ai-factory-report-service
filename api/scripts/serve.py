"""The production server: Uvicorn with the application's JSON logs (core US-26).

Managed by ai-factory-core (stack package `fastapi`): do not edit. The image starts
`python -m scripts.serve --host 0.0.0.0`; development keeps `uv run uvicorn app.main:app --reload`.

Settings come from the environment (or `.env`): `PORT` (8000), `WEB_CONCURRENCY` (worker
processes, 1: the platform scales replicas), `FORWARDED_ALLOW_IPS` (the proxies whose
`X-Forwarded-*` headers are trusted, loopback by default) and `GRACEFUL_SHUTDOWN_TIMEOUT`
(seconds running requests get after SIGTERM, 25: below the usual 30 s termination grace).

The server sets no request body limit of its own (core T-30): the application's `BodyLimit`
answers an oversize body with a 413 problem, and nothing in front may refuse less. Uvicorn has
no body limit, and `limit_concurrency` stays unset, so it never answers 503 itself either.

Usage: python -m scripts.serve [--app MODULE:ATTRIBUTE] [--host HOST] [--port PORT]
"""

from __future__ import annotations

import argparse
import logging

import uvicorn
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.logging import configure_logging
from app.core.settings import get_settings

APP = "app.main:app"
LOOPBACK = "127.0.0.1"
logger = logging.getLogger(__name__)


class ServerSettings(BaseSettings):
    """The server's own settings; a product's `Settings` needs no field for them."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    port: int = Field(default=8000, ge=0, le=65535)
    web_concurrency: int = Field(default=1, ge=1)
    forwarded_allow_ips: str = LOOPBACK
    graceful_shutdown_timeout: int = Field(default=25, ge=0)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Start the production server (Uvicorn).")
    parser.add_argument("--app", default=APP, help=f"the ASGI application, default {APP}")
    parser.add_argument(
        "--host", default=LOOPBACK, help="the interface to listen on; the image passes 0.0.0.0"
    )
    parser.add_argument("--port", type=int, default=None, help="default: PORT, else 8000")
    args = parser.parse_args(argv)
    server = ServerSettings()
    settings = get_settings()
    # Before Uvicorn starts, so its own messages (and every worker's, through create_app) are JSON.
    configure_logging(settings.service_name, settings.log_level)
    port = server.port if args.port is None else args.port
    logger.info(
        "server_starting",
        extra={"host": args.host, "port": port, "workers": server.web_concurrency},
    )
    try:
        uvicorn.run(
            args.app,
            host=args.host,
            port=port,
            workers=server.web_concurrency,
            proxy_headers=True,
            forwarded_allow_ips=server.forwarded_allow_ips,
            timeout_graceful_shutdown=server.graceful_shutdown_timeout,
            log_config=None,  # keep the application's JSON handler; Uvicorn's loggers propagate to it
            server_header=False,
        )
    except Exception:
        # A refused configuration (GR-AUTH-005) fails the start as one JSON entry, not a bare traceback.
        logger.exception("server_failed")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
