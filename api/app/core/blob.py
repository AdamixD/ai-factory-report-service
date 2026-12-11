"""Report files in Azure Blob Storage (T-03): the product's own client of one private container.

The bytes of a report's file live in a blob named `<reportId>.<format>`; `report_file.blob_name`
names it. The store is built lazily from the settings (`app.core.settings`): a missing configuration
never fails the start, `/health`, `/ready` or a request that does not touch a file, and each operation
then raises `BlobStoreUnavailable`. `BLOB_CONNECTION_STRING` reaches the emulator of api/compose.yaml
locally and in CI; production reads `BLOB_ACCOUNT_URL` with the platform's identity, which T-05 wires
(core US-31), so until then the store is unavailable there. No error or log entry carries a file's
content (NFR-11): the SDK's request logging stays at WARNING.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from functools import lru_cache

from azure.core.exceptions import AzureError, ResourceExistsError, ResourceNotFoundError
from azure.storage.blob import BlobServiceClient, ContainerClient, ContentSettings

from app.core.settings import Settings, get_settings

logger = logging.getLogger(__name__)

# The SDK logs every request line at INFO; the request's URL names the blob, never its content, but
# the service's log stays its own (NFR-11, NFR-12).
logging.getLogger("azure").setLevel(logging.WARNING)

CHUNK_BYTES = 4 * 1024 * 1024
"""The largest part of a file one download request fetches: a download holds one part in memory at a
time (the SDK's first request would otherwise fetch up to 32 MiB, a whole 10 MB file)."""


class BlobStoreError(RuntimeError):
    """The store failed: unreachable, refused or not configured. Its message names the operation and
    the SDK's error type, never a file's content; `cause_type` is that type for the log."""

    def __init__(self, message: str, cause_type: str | None = None) -> None:
        super().__init__(message)
        self.cause_type = cause_type or type(self).__name__


def _failed(operation: str, exc: AzureError) -> BlobStoreError:
    return BlobStoreError(f"{operation}: {type(exc).__name__}", type(exc).__name__)


def _parts(chunks: Iterator[bytes]) -> Iterator[bytes]:
    """The parts of a download; a failure fetching a later part is a `BlobStoreError` too."""
    try:
        yield from chunks
    except AzureError as exc:
        raise _failed("read", exc) from exc


class BlobStoreUnavailable(BlobStoreError):
    """The store has no usable configuration (no connection string, or no credential for the account
    URL until T-05)."""


class BlobStore:
    """One container of report files: put, open, delete."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._container: ContainerClient | None = None

    @property
    def container_name(self) -> str:
        return self._settings.blob_container

    def _client(self) -> ContainerClient:
        if self._container is None:
            secret = self._settings.blob_connection_string
            if secret is None:
                raise BlobStoreUnavailable(
                    "no BLOB_CONNECTION_STRING; BLOB_ACCOUNT_URL needs the platform's identity (T-05)"
                )
            service = BlobServiceClient.from_connection_string(
                secret.get_secret_value(), max_single_get_size=CHUNK_BYTES, max_chunk_get_size=CHUNK_BYTES
            )
            self._container = service.get_container_client(self._settings.blob_container)
        return self._container

    def put(self, name: str, content: bytes, media_type: str) -> None:
        """Store `content` as the blob `name`, replacing one of the same name."""
        try:
            self._client().upload_blob(
                name, content, overwrite=True, content_settings=ContentSettings(content_type=media_type)
            )
        except AzureError as exc:
            raise _failed("put", exc) from exc

    def open(self, name: str) -> Iterator[bytes] | None:
        """The chunks of the blob `name`, or None when it does not exist. The first chunk is fetched
        before this returns, so a missing blob is known before a response starts."""
        try:
            downloader = self._client().download_blob(name)
        except ResourceNotFoundError:
            return None
        except AzureError as exc:
            raise _failed("open", exc) from exc
        return _parts(downloader.chunks())

    def delete(self, name: str) -> None:
        """Delete the blob `name`; a blob that does not exist is not an error."""
        try:
            self._client().delete_blob(name)
        except ResourceNotFoundError:
            logger.info("report_blob_absent", extra={"blob_name": name})
        except AzureError as exc:
            raise _failed("delete", exc) from exc

    def create_container(self) -> None:
        """Create the container if it does not exist (locally and in tests; T-05 creates it in Azure)."""
        try:
            self._client().create_container()
        except ResourceExistsError:
            return  # already there: nothing to create
        except AzureError as exc:
            raise _failed("create_container", exc) from exc

    def delete_container(self) -> None:
        """Delete the container with its blobs (tests only)."""
        try:
            self._client().delete_container()
        except ResourceNotFoundError:
            return  # already gone: nothing to delete
        except AzureError as exc:
            raise _failed("delete_container", exc) from exc


@lru_cache
def blob_store() -> BlobStore:
    """The process's store of report files; the API takes it as a dependency, the scripts call it."""
    return BlobStore(get_settings())
