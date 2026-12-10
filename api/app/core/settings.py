"""Settings: the only module that reads the environment (GR-SEC-001, ADR-0049).

Secrets are `SecretStr`, so they never reach a log or a `repr`. A product adds its own
fields here; an upstream's base URL and secrets are named in `contracts/upstreams.yaml`
and read through `upstream_env`.
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    service_name: str = "api"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    # The request body limit in bytes (core T-30): the application answers an oversize body with a
    # 413 problem; a server or proxy in front may only have a higher limit.
    max_body_size: int = 10 * 1024 * 1024
    # Requests per second per consumer, counted by the token's subject in the database every replica
    # shares (NFR-02, ADR-0003, app/core/rate_limit.py); at least 1.
    rate_limit_per_second: int = Field(default=20, ge=1)

    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "app"
    db_user: str = "postgres"
    db_password: SecretStr = SecretStr("")

    # The list of upstreams; empty means `contracts/upstreams.yaml` of the repository.
    upstreams_file: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()


def upstream_env(name: str) -> str | None:
    """The value of a variable named in `contracts/upstreams.yaml` (a URL or a secret)."""
    return os.environ.get(name)
