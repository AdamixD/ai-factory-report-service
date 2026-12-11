# Quickstart: report files in Blob Storage

## Prerequisites

In `api/`:

```bash
docker compose -f compose.yaml up -d --wait db idp azurite
export BLOB_CONNECTION_STRING=UseDevelopmentStorage=true
uv sync
uv run python -m scripts.migrate
```

## Validate

1. Tests: `uv run pytest -m 'db and not contract'` – the blob tests use a throwaway container and
   delete it.
2. Checks: `uv run python -m scripts.db_checks` (the migrations equal `docs/generated/schema.sql`),
   `uv run python -m scripts.gates all --base origin/develop` (the contract is unchanged).
3. By hand: start the API and the worker, create a recipe card, wait until it is available, download
   it; the container `report-files` holds `<reportId>.pdf`, and `report_file` holds only its name.
   Delete the blob and download again: 500 and a `report_file_missing` log entry.
4. Purge: set a report's expiry in the past and run `uv run python -m scripts.purge_reports`; its
   blob is gone and the report reads expired.

Stop the emulator with `docker compose -f compose.yaml --profile blob down`.
