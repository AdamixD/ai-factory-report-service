---
paths:
  - "api/app/**"
  - "api/migrations/**"
  - "api/scripts/**"
  - "api/tests/**"
  - "api/Dockerfile"
  - "api/Dockerfile.dockerignore"
  - "api/system-packages.txt"
---
# Logging (generated from policies/logging/POLICY.md – do not edit)

- GR-LOG-001 MUST: Every application log entry is one JSON object with `timestamp`, `level`, `service`, `event` and `trace_id` (`null` outside a request or job), as defined in `log-entry.schema.json`.

  ```text
  # Incorrect
  2026-11-29 10:00:01 INFO order 42 paid
  # Correct
  {"timestamp":"2026-11-29T10:00:01Z","level":"info","service":"formula-api","event":"order_paid","trace_id":"4bf92f3577b34da6a3ce929d0e0e4736","order_id":42}
  ```

- GR-LOG-002 MUST: Application code writes diagnostics only through the configured logger.

  ```python
  # Incorrect
  print(f"retrying {job_id}")
  # Correct
  logger.warning("job_retry", job_id=job_id)
  ```

- GR-LOG-003 MUST: The logger replaces the value of any field named `password`, `secret`, `token`, `api_key`, `authorization` or `cookie` (case-insensitive, also as a name suffix) with `[REDACTED]`.

  ```text
  # Incorrect
  {"event":"login_failed","user":"ana","password":"hunter2"}
  # Correct
  {"event":"login_failed","user":"ana","password":"[REDACTED]"}
  ```

- GR-LOG-004 SHOULD: `event` is a stable snake_case name, and variable data goes into separate fields.

  ```python
  # Incorrect
  logger.info(f"user {user_id} exported {n} rows")
  # Correct
  logger.info("rows_exported", user_id=user_id, rows=n)
  ```
