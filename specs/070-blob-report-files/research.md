# Research: Keep report files in Azure Blob Storage

## SDK and client

- **Decision**: `azure-storage-blob` 12.31.1, the synchronous `ContainerClient`, wrapped by the
  product's `app/core/blob.py`.
- **Rationale**: the opt-in of core T-74 is this package in `api/uv.lock`; the API's routes and the
  worker are synchronous (SQLAlchemy sync sessions), so the sync client fits; core ships no adapter
  (T-74). MIT licence.
- **Alternatives considered**: the `aio` client (the routes are sync; no gain); raw REST calls with
  `httpx2` (re-implements signing; GR-AUTH-001 routes HTTP through upstreams); a core adapter (none
  until US-31 or a second consumer).

## Credential

- **Decision**: a connection string (`BLOB_CONNECTION_STRING`, a `SecretStr`) outside production
  only; `BLOB_ACCOUNT_URL` is read but no credential is wired; in production the store raises
  `BlobStoreUnavailable` on use until T-05.
- **Rationale**: `azure.identity` is banned (GR-AUTH-006) until core US-31 decides the credential;
  the PO moved the managed identity to T-05.
- **Alternatives considered**: an account key in production (a long-lived secret; the E5 grilling
  chose managed identity); a SAS token (the same).

## Streaming

- **Decision**: `download_blob(...).chunks()` fed to a `StreamingResponse`; `Content-Length` from
  `report.file_size_cnt`.
- **Rationale**: the SDK fetches the first range when `download_blob` is called, so a missing blob
  (`ResourceNotFoundError`) is known before the response starts and can still become 500 or 410;
  chunks keep memory to one range (SC-005).
- **Alternatives considered**: `readall()` (the whole 10 MB in memory); a signed URL redirect
  (changes the contract and exposes the store to consumers).

## Consistency between the database and the store

- **Decision**: upload before the outcome transaction and delete the blob when the transaction does
  not record it; in the purge, delete blobs before the commit.
- **Rationale**: no row ever points to a blob that was never written; an orphan blob is harmless
  (nothing reads it) and is deleted at once or by T-05's lifecycle rule; a purge that fails rolls
  back and repeats, and an expired report whose blob is already gone still answers 410.
- **Alternatives considered**: upload inside the locked transaction (holds a row lock over network
  I/O); delete blobs after the commit (a failure leaves blobs past retention until the lifecycle
  rule).

## Tests

- **Decision**: a throwaway container per test session on Azurite (`BLOB_CONNECTION_STRING`), failing,
  never skipping, when it is not reachable, like the database (ADR-0055).
- **Rationale**: core T-74's contract for tests marked `db`; CI starts Azurite once the lock holds the
  package.
- **Alternatives considered**: an in-memory fake for all tests (would not test the SDK's error types
  and chunking); a fake is used only where a store must fail on purpose.
