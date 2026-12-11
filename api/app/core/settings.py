"""Settings: the only module that reads the environment (GR-SEC-001, ADR-0049).

Secrets are `SecretStr`, so they never reach a log or a `repr`. A product adds its own
fields here; an upstream's base URL and secrets are named in `contracts/upstreams.yaml`
and read through `upstream_env`.
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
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

    # Report files in Azure Blob Storage (T-03, app/core/blob.py). The connection string is for the
    # emulator of api/compose.yaml locally and in CI only (`UseDevelopmentStorage=true`) and is refused
    # in production; production reads the account URL with the platform's identity, wired by T-05
    # (core US-31; until then azure.identity stays banned, GR-AUTH-006).
    blob_connection_string: SecretStr | None = None
    blob_account_url: str = ""  # read by no code until T-05 wires the platform's identity
    blob_container: str = Field(default="report-files", min_length=3, max_length=63)

    @model_validator(mode="after")
    def _no_connection_string_in_production(self) -> Settings:
        if self.environment == "production" and self.blob_connection_string is not None:
            raise ValueError("BLOB_CONNECTION_STRING is refused in production: use BLOB_ACCOUNT_URL (T-05)")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


def upstream_env(name: str) -> str | None:
    """The value of a variable named in `contracts/upstreams.yaml` (a URL or a secret)."""
    return os.environ.get(name)
