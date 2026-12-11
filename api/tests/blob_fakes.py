"""Stores of report files for the tests (T-03): a check of the session's container and a store whose
chosen operations fail as an unreachable Azure Blob Storage would."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

from app.core.blob import BlobStore, BlobStoreError, blob_store
from app.core.settings import get_settings


def has_blob(uid: uuid.UUID | str, format_code: str = "pdf") -> bool:
    """Whether the session's container holds the file of report `uid`."""
    return blob_store().open(f"{uid}.{format_code}") is not None


class FailingStore(BlobStore):
    """The session's store, except that each operation named in `failing` raises the error of an
    unreachable store (`ServiceRequestError`)."""

    def __init__(self, *failing: str) -> None:
        super().__init__(get_settings())
        self.failing = set(failing)

    def _fail(self, operation: str) -> None:
        if operation in self.failing:
            raise BlobStoreError(f"{operation}: ServiceRequestError", "ServiceRequestError")

    def put(self, name: str, content: bytes, media_type: str) -> None:
        self._fail("put")
        super().put(name, content, media_type)

    def open(self, name: str) -> Iterator[bytes] | None:
        self._fail("open")
        return super().open(name)

    def delete(self, name: str) -> None:
        self._fail("delete")
        super().delete(name)
