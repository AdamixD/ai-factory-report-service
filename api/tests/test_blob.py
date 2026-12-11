"""The store of report files in Azure Blob Storage (T-03: FR-009, FR-010, FR-011 of its spec).

Tests marked `db` run on the emulator of api/compose.yaml in the session's throwaway container
(tests/conftest.py); the others need no store.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from azure.core.exceptions import ServiceResponseError
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.core import readiness
from app.core.blob import CHUNK_BYTES, BlobStore, BlobStoreError, BlobStoreUnavailable, _parts
from app.core.db import database_url
from app.core.settings import Settings, get_settings
from app.reports.service import _logged


def test_production_refuses_a_connection_string() -> None:
    with pytest.raises(ValidationError, match="BLOB_CONNECTION_STRING is refused in production"):
        Settings(environment="production", blob_connection_string=SecretStr("UseDevelopmentStorage=true"))


def test_production_reads_the_account_url_without_a_connection_string() -> None:
    settings = Settings(  # no ValidationError: production names the account, not a connection string
        environment="production",
        blob_connection_string=None,
        blob_account_url="https://example.blob.core.windows.net",
    )
    assert settings.blob_account_url == "https://example.blob.core.windows.net"


def test_a_store_without_a_connection_string_fails_on_use_never_when_built() -> None:
    """Until T-05 wires the platform's identity, production has no usable credential."""
    store = BlobStore(Settings(blob_connection_string=None, blob_account_url="https://example.invalid"))
    with pytest.raises(BlobStoreUnavailable):
        store.put("x.pdf", b"x", "application/pdf")
    with pytest.raises(BlobStoreUnavailable):
        store.open("x.pdf")


def test_health_answers_without_a_store(app: FastAPI) -> None:
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


@pytest.mark.db
def test_ready_does_not_depend_on_the_store(
    app: FastAPI, database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FR-011: an outage of the store never takes the replicas out of service."""

    def unreachable(_: BlobStore) -> None:
        raise BlobStoreUnavailable("unreachable")

    monkeypatch.setattr(BlobStore, "_client", unreachable)
    probe = readiness.Probe(database_url(get_settings(), database))
    app.dependency_overrides[readiness.get_probe] = lambda: probe
    try:
        with TestClient(app) as client:
            assert client.get("/ready").status_code == 200
    finally:
        probe.engine.dispose()


@pytest.mark.db
def test_a_put_blob_opens_with_the_same_bytes(store: BlobStore) -> None:
    store.put("same.pdf", b"%PDF-1.7 bytes", "application/pdf")
    chunks = store.open("same.pdf")
    assert chunks is not None
    assert b"".join(chunks) == b"%PDF-1.7 bytes"


@pytest.mark.db
def test_a_missing_blob_opens_as_none(store: BlobStore) -> None:
    assert store.open("never-stored.pdf") is None


@pytest.mark.db
def test_deleting_a_missing_blob_is_no_error(store: BlobStore) -> None:
    store.put("deleted.csv", b"a;b\n", "text/csv")
    store.delete("deleted.csv")
    store.delete("deleted.csv")
    assert store.open("deleted.csv") is None


@pytest.mark.db
def test_a_10_mb_file_opens_in_parts(store: BlobStore) -> None:
    """SC-005: a download holds one part at a time, never the whole file."""
    content = bytes(range(256)) * (10 * 1024 * 1024 // 256)
    store.put("large.pdf", content, "application/pdf")
    chunks = store.open("large.pdf")
    assert chunks is not None
    parts = list(chunks)
    assert len(parts) > 1
    assert max(len(part) for part in parts) <= CHUNK_BYTES
    assert b"".join(parts) == content


def test_a_part_that_fails_mid_download_is_a_store_error_with_the_sdks_type() -> None:
    """R1-3: a later part's failure is a `BlobStoreError` like the first request's."""

    def chunks() -> Iterator[bytes]:
        yield b"first"
        raise ServiceResponseError("connection reset")

    parts = _parts(chunks())
    assert next(parts) == b"first"
    with pytest.raises(BlobStoreError) as raised:
        next(parts)
    assert raised.value.cause_type == "ServiceResponseError"


def test_a_store_failing_mid_download_is_logged_with_the_report_and_re_raised(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """R2-1: the headers are gone, so the log entry is what tells operations which report broke."""

    def chunks() -> Iterator[bytes]:
        yield b"first"
        raise BlobStoreError("read: ServiceResponseError", "ServiceResponseError")

    parts = _logged(chunks(), "3f2c1e4a-0000-4000-8000-000000000001")
    with caplog.at_level("ERROR", logger="app.reports.service"):
        assert next(parts) == b"first"
        with pytest.raises(BlobStoreError):
            next(parts)
    entries = [r for r in caplog.records if r.getMessage() == "report_file_stream_error"]
    assert [(r.levelname, r.__dict__["report_uid"], r.__dict__["error_type"]) for r in entries] == [
        ("ERROR", "3f2c1e4a-0000-4000-8000-000000000001", "ServiceResponseError")
    ]
