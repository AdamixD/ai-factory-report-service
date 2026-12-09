---
paths:
  - "api/app/**"
  - "api/migrations/**"
  - "api/scripts/**"
  - "api/tests/**"
  - "api/Dockerfile"
  - "api/Dockerfile.dockerignore"
  - "api/system-packages.txt"
  - "contracts/**"
---
# Errors (generated from policies/errors/POLICY.md – do not edit)

- GR-ERR-001 MUST: An `except` / `catch` block is never empty: it re-raises, logs or handles the error in code.

  ```python
  # Incorrect
  try:
      sync_orders()
  except Exception:
      pass
  # Correct
  try:
      sync_orders()
  except Exception:
      logger.exception("orders_sync_failed")
      raise
  ```

- GR-ERR-002 MUST: An error raised while handling another keeps the original as its cause.

  ```python
  # Incorrect
  except KeyError:
      raise FormulaNotFound(formula_id)
  # Correct
  except KeyError as e:
      raise FormulaNotFound(formula_id) from e
  ```

- GR-ERR-003 MUST: HTTP error responses are RFC 9457 Problem Details: `Content-Type: application/problem+json` with at least `type`, `title` and `status`.

  ```text
  # Incorrect
  HTTP/1.1 404  {"error": "not found"}
  # Correct
  HTTP/1.1 404  Content-Type: application/problem+json
  {"type": "https://errors.example.com/formula-not-found", "title": "Formula not found", "status": 404}
  ```

- GR-ERR-004 MUST: A 5xx response body carries only `type`, `title`, `status` and `trace_id`; the details stay in the log.

  ```text
  # Incorrect
  {"title": "Internal Server Error", "status": 500, "detail": "psycopg.errors.UndefinedTable: relation \"formulas\" ... File \"/app/src/repo.py\", line 42"}
  # Correct
  {"type": "about:blank", "title": "Internal Server Error", "status": 500, "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736"}
  ```
