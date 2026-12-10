---
status: accepted
date: 2026-12-10
decision-date: 2026-12-10
deciders: maintainer
supersedes:
superseded-by:
refines:
---
# ADR-0003 Share the request limit's counters between API replicas in PostgreSQL

## Context and Problem Statement
NFR-02 limits each consumer to 20 requests per second and answers the excess with a 429 problem
and `Retry-After`. Since US-02 (#17) `api/app/core/rate_limit.py` counts calls per token subject in
a fixed one-second window held in the memory of each API instance; `docs/tech.md` (Request limit)
says this holds only for one instance "until the platform (E5)". The E5 grilling (#56, product owner
2026-12-10, Q3) runs the API with at least two replicas so that a deployment or a failed instance does
not break NFR-04; with per-instance counters a consumer could then send 20 requests per second to
each replica. The service already has its own PostgreSQL 16, which since ADR-0002 also holds the
rendering queue; `api/compose.yaml` and the CI workflows are managed by ai-factory-core, so a new
local service (such as Redis) is a change request to core. Where do the counters live, so that every
replica enforces one limit per consumer?

## Decision Drivers
- One limit per consumer across every API replica (NFR-02).
- No new infrastructure and no change to a core-managed file (as for ADR-0002); nothing is deployed
  yet and cloud deployment waits for core's US-31 and the maintainer (E5).
- Counting must not threaten the acceptance time (NFR-10, p95 under 300 ms).
- The 429 stays a problem document with `Retry-After` (GR-ERR-003) and stays covered by the contract
  gates (gate 3).
- Low load: two consumers today (formula-maker, blade-maker), so at most about 40 counted calls per
  second at their limits.

## Considered Options
1. A PostgreSQL table of counters per subject and second, updated with one statement per call.
2. Redis (Azure Cache for Redis or Azure Managed Redis in production, a Redis service locally and in CI).
3. The platform's gateway (Azure API Management `rate-limit-by-key` on the token's subject).
4. Keep per-instance counters and divide the limit by the number of replicas.

## Decision Outcome
Chosen option: "1", because it gives one exact limit across replicas with the database the service
already runs, without a new service or a core change.

- **Table**: an unlogged table keyed by the token subject and the window (the whole second of the
  database clock), holding the count; it enters `docs/data-model.md` through `af-derive-model` in
  the task that builds it (a model change after P3, core ADR-0039).
- **Counting**: each `/v1` call after authentication runs one
  `INSERT … ON CONFLICT (subject, window) DO UPDATE SET count = count + 1 RETURNING count`; a count
  above `RATE_LIMIT_PER_SECOND` answers the 429 problem with `Retry-After: 1` as today. `/health` and
  `/ready` stay outside it.
- **Clean-up**: windows older than a minute are deleted by the purge (`scripts.purge_reports`) or by
  the counting statement itself; an unlogged table loses its rows on a database crash, which only
  resets the current second's counts.
- **Failure**: if the database cannot count, the call fails as any call that needs the database does
  (the service cannot accept or read reports without it); no fail-open path.
- **Tests**: the existing limit tests run against the shared counter, and a test with two application
  instances on one database shows one limit across both.

### Consequences
- Good: one limit for every replica; no new service, secret or core change; local dev, CI and the
  image stay as they are.
- Good: the counter commits independently of the request's own transaction, so a refused or failed
  request still counts.
- Bad: one extra small write per `/v1` call on the database that also holds the queue; acceptable at
  the expected load, revisited if the platform or the load brings Redis.
- Bad: the window follows the database clock, not the instance's; `Retry-After: 1` stays an
  approximation, as today.

### Confirmation
- Tests in `api/tests/` marked `db`: two application instances on one database refuse the 21st call
  of one subject within a second; another subject is not affected; the 429 is a problem document with
  `Retry-After`.
- Gate 3 (`tests/contract/overrides.py`) still raises the limit for Schemathesis.
- Review: no change to `api/compose.yaml`, `api/Dockerfile` or a managed workflow
  (`.factory/manifest.json`); `docs/tech.md` (Request limit) names the shared counter.

## Pros and Cons of the Options

### 1. PostgreSQL counters
- Good: exact across replicas; no new infrastructure; transactional tooling and tests already exist.
- Bad: a write per call on the main database; one more table to clean up.

### 2. Redis
- Good: the usual tool for counters; atomic increments with expiry; lower latency; takes load off
  PostgreSQL.
- Bad: a new service in production and in the core-managed `api/compose.yaml` and CI (a core change
  request); another secret and another failure mode (fail open or closed); more cost.

### 3. The platform's gateway
- Good: no code; the limit applies before the request reaches the service.
- Bad: configured outside the repository; the 429 problem document and `Retry-After` must be rebuilt
  in the gateway's policy language; gate 3 no longer covers it; ties the service to one gateway
  product that core's US-31 has not chosen.

### 4. Per-instance counters with a divided limit
- Good: no change beyond a setting.
- Bad: inexact (a consumer whose calls land unevenly is refused early); the setting must follow the
  replica count, which scaling changes at run time.

## More Information
- Related: NFR-02, NFR-04, NFR-10, ADR-0002; E5 (roadmap), T-02; product owner's E5 grilling round 1
  (#56, 2026-12-10, Q6).
