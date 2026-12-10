---
status: accepted
date: 2026-12-10
decision-date: 2026-12-10
deciders: maintainer
supersedes:
superseded-by:
refines: ADR-0001
---
# ADR-0002 Generate reports asynchronously with a PostgreSQL queue and a separate worker process

## Context and Problem Statement
CR-003 makes report generation asynchronous: creating a report answers 202 with its ID in state
queued (FR-21, FR-22), the service renders it later and the consumer reads its state (FR-23).
Acceptance must answer in under 300 ms at p95 (NFR-10), a report of up to 50 pages must be
available within 30 s of acceptance at p95 (NFR-09), a report not rendered within its bound fails
(FR-25, BR-15; 120 s, US-06 grilling), the input is kept only while the report is queued or
generating (NFR-11) and rendering logs carry the accepting request's trace ID (NFR-12). ADR-0001
rendered synchronously in the request. Rendering with WeasyPrint is CPU-bound Python. The service
already has its own PostgreSQL 16 (`api/compose.yaml`); the compose file, the image
(`api/Dockerfile`) and the CI workflows are managed by ai-factory-core and change only through
core. The platform that will schedule processes arrives with E5. Where do accepted reports wait,
and which process renders them?

## Decision Drivers
- No new infrastructure and no change to a core-managed file: the worker starts locally, in CI
  and in the image as they are (product owner, US-06 grilling round 1, Q7).
- Rendering never slows acceptance (NFR-10).
- The input and the job survive a restart; it is a business secret and is deleted with the job's
  end (NFR-11), in the same transaction as the report's state.
- Several API replicas and several workers may run; each report is rendered once.
- The state, the input and the file change together, so a report is never available without a
  file or failed with its input still stored.

## Considered Options
1. PostgreSQL as the queue (the queued report row is the job, the input in a table of its own)
   and a separate worker process from the same image.
2. PostgreSQL as the queue and worker threads inside the API process.
3. Celery (or another task framework) with Redis as the broker.
4. FastAPI background tasks in the accepting request's process.

## Decision Outcome
Chosen option: "1", because it needs nothing beyond the service's own database and image and keeps
CPU-bound rendering out of the process that answers requests.

- **Queue**: a report in state `queued` is the job. Its input is the row of `report_input`
  (`input_json`, the accepting request's `trace_id`), inserted in the transaction that inserts the
  report (docs/data-model.md). There is no separate job table or job ID (CR-003).
- **Claim**: a worker takes the oldest queued report still within its bound with
  `SELECT … FOR UPDATE SKIP LOCKED LIMIT 1`, sets it `generating` and commits, then renders
  outside any transaction. Concurrent workers never take the same report.
- **Finish**: in one transaction the worker locks the report again; if it is still `generating`
  and within its bound, it stores the file and the rendering columns and sets `available`, or sets
  `failed` with an error code and the failure time; either way it deletes the `report_input` row.
  A report past its bound is recorded as failed with `generation_timeout` instead, so a read that
  already computed the timeout never changes its answer.
- **Timeouts**: reads compute `generation_timeout` from the acceptance time (as US-07 computes
  expiry), and the worker on each poll and the purge on each run record it and delete the input.
- **Process**: `python -m scripts.render_worker` (a command of the existing image, like the
  migration step), one report at a time, polling about once a second when idle; `SIGTERM` stops it
  after the current report. It runs with the API's settings (`DB_*`) as the system user. Locally it
  runs next to `uvicorn` with `uv run`; in the image as `docker run <image> python -m
  scripts.render_worker`; CI tests call its single step in process. The platform runs and scales it
  from E5.
- **No retry**: a failure is final (US-06 grilling Q3); a worker that dies mid-render leaves the
  report generating until the bound fails it.

### Consequences
- Good: no broker, no new image, no core change; the job, its input and the report's state commit
  together; workers scale apart from the API.
- Good: reads stay correct while no worker runs: a stuck report reads failed after 120 s.
- Bad: polling adds up to about a second of queue time and a light query per idle second per worker.
- Bad: until E5 schedules it, somebody must start the worker next to the API; without it every
  report times out.
- Bad: PostgreSQL carries the queue's load; acceptable at 20 requests per second per consumer
  (NFR-02), revisited if the platform brings a broker.

### Confirmation
- Tests in `api/tests/` (marked `db`) run two claims concurrently and see each report rendered once,
  check the input deleted at every exit from queued or generating, the timeout computed and
  recorded, and the trace ID on the worker's logs.
- Review: no change to `api/compose.yaml`, `api/Dockerfile` or a managed workflow
  (`.factory/manifest.json`); `docs/tech.md` names the worker command.

## Pros and Cons of the Options

### 1. PostgreSQL queue and a separate worker process
- Good: no new infrastructure; transactional with the report; rendering isolated from acceptance.
- Good: the same image and settings; scales by running more workers.
- Bad: one more process to run (by hand until E5); polling latency.

### 2. PostgreSQL queue and worker threads in the API process
- Good: nothing extra to run.
- Bad: CPU-bound rendering holds the interpreter lock and slows acceptance (NFR-10); scaling
  rendering means scaling the API; a deployment's graceful shutdown must also wait for renders.

### 3. Celery with Redis
- Good: mature retries, scheduling and monitoring.
- Bad: a new service in `api/compose.yaml` and the deployment (a core change request); the job and
  the report's state live in two stores, so the input's deletion and the state change are not
  atomic; more to secure for a business secret.

### 4. FastAPI background tasks
- Good: least code.
- Bad: a restart loses accepted reports; rendering runs in the API process (as option 2); no
  control over concurrency.

## More Information
- Refines ADR-0001: its PDF engine and versioned templates stand; its synchronous rendering in the
  request is replaced by the worker.
- Related: CR-003, FR-21, FR-22, FR-23, FR-25, FR-27, NFR-09, NFR-10, NFR-11, NFR-12, NFR-13,
  BR-14, BR-15; US-06 (#45), specs/045-async-report-generation/; E5 (platform scheduling).
