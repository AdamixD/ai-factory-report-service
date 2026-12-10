# Feature Specification: Share the request limit's counters between API replicas

**Feature Branch**: `feat/58-shared-request-limit-counters`

**Created**: 2026-12-10

**Status**: Draft

**Input**: User description: "Issue #58 (Task T-02 under epic E5 #57), branch feat/58-shared-request-limit-counters: share the request limit's counters (NFR-02, 20 requests per second per consumer, 429 problem with Retry-After) between API replicas in PostgreSQL per ADR-0003 (an unlogged counter table, one upsert per /v1 call, old windows deleted by the purge); fold in the open P3 remarks R3-1..R3-4 of specs/045-async-report-generation/review.md."

## Clarifications

### Session 2026-12-10 (feature grilling with the product owner (coordinator); PO 2026-12-10: yes to all four recommendations)

- Q: Where do the counters live? → A: In the service's own PostgreSQL, as ADR-0003 (accepted 2026-12-10) decides: one counter per consumer and whole second of the database clock, incremented by one statement per call; no new service and no change to a file managed by ai-factory-core.
- Q: How is the counter stored under the data model convention? → A: A technical table (the concept request count; physical name `request_cnt`, the model's abbreviation, GR-DATA-005) with its own surrogate key, the consumer's token subject and the second as its alternate key, the number of calls, and the audit create columns written as the system user; no foreign key to `consumer`, because a consumer that only reads has no consumer row. A new concept "request count" enters the domain model and the glossary. The migration creates the table unlogged (a database crash only resets the current second's counts); the convention has no marker for that, so the model's introduction, `docs/tech.md` and migration 0005 say it (the table's definition stays the glossary's meaning).
- Q: Who deletes old counters? → A: The purge (`python -m scripts.purge_reports`) deletes the counters of seconds older than one minute and reports how many in its log entry; the platform runs it hourly (T-05), so a counter stays until the first purge more than a minute after its second.
- Q: Does a refused or failed call count? → A: Yes. The count commits before the operation runs, so a call refused with 429, refused with 422 or failing later still counts (ADR-0003); a call refused with 401 is not counted (authentication comes first) and the probes are outside the limit, as today.
- Q: What if the database cannot count? → A: The call fails as every call that needs the database does; there is no path that lets calls through uncounted (ADR-0003).
- Q: What happens to the open remarks R3-1..R3-4 of `specs/045-async-report-generation/review.md`? → A: Fixed in the files this task touches: `docs/tech.md` says that `generation_ms` is null for a report that timed out while queued (R3-1), the two lines over 110 characters are wrapped (R3-2, R3-3), and the test comment names the column length that refuses the long file name (R3-4); 045's directory stays as the record of the merged feature (specs are immutable, constitution II; CI `Spec artefacts`), so this feature's review record and the pull request description record them as fixed.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - One request limit per consumer across every API replica (Priority: P1)

A consumer (formula-maker, blade-maker) calls the API, which runs as two or more replicas behind one address. However its calls are spread over the replicas, it can make at most 20 calls in one second; the 21st call of that second is refused with 429 and `Retry-After`, whichever replica receives it. Other consumers are not affected.

**Why this priority**: It is the task itself: the platform runs at least two API replicas (E5), and with per-replica counters a consumer could send 20 calls per second to each (NFR-02, ADR-0003).

**Independent Test**: Start two application instances on one database, send 20 calls of one consumer split between them within one second and a 21st to either; see 429 with `Retry-After` and a problem document; a call of another consumer in the same second succeeds.

**Acceptance Scenarios**:

1. **Given** two API instances on one database, **When** one consumer sends 20 calls within one second, split between the instances, **Then** every call is answered as it would be without the limit.
2. **Given** the same second, **When** the consumer sends a 21st call to either instance, **Then** the service answers 429 with `Retry-After: 1` and a problem document.
3. **Given** that second, **When** another consumer calls either instance, **Then** its call is not refused by the limit.
4. **Given** a consumer refused in one second, **When** the next second begins, **Then** its calls are accepted again.
5. **Given** a single instance, **When** a consumer sends more than 20 calls in a second to the create or the read operations, **Then** the excess is refused with 429 exactly as before this change.

---

### User Story 2 - Probes and unauthenticated calls stay outside the limit (Priority: P2)

The platform's probes (`/health`, `/ready`) and calls without a valid token are never counted, so a probe never uses a consumer's budget and a refused token never fills the counter store.

**Why this priority**: Unchanged behaviour that the move to a shared store must keep.

**Independent Test**: With a limit of one call per second, call the probes and a `/v1` operation without a token several times; see 200 and 401, never 429, and no counter stored.

**Acceptance Scenarios**:

1. **Given** a limit of one call per second, **When** the probes are called three times, **Then** each answers 200.
2. **Given** the same, **When** a `/v1` operation is called three times without a token, **Then** each answers 401.

---

### User Story 3 - Old counters are cleaned up (Priority: P3)

An operator's purge deletes the counters of seconds older than a minute, so the counter store stays small.

**Why this priority**: Housekeeping; the table grows by at most one row per consumer per second of use.

**Independent Test**: Store counters for a second two minutes ago and for the current second; run the purge; only the current one remains and the purge's log entry counts the deleted ones.

**Acceptance Scenarios**:

1. **Given** counters older than one minute and a counter of the current second, **When** the purge runs, **Then** the old counters are deleted, the current one stays, and the purge's log entry reports how many it deleted.
2. **Given** no old counters, **When** the purge runs again, **Then** it deletes nothing and reports zero.

### Edge Cases

- Calls of one consumer arrive at the same moment on two replicas: both are counted, none is lost (the increment is atomic).
- A call that is refused for another reason after counting (422, 403, 404, 409) still counts toward the limit.
- The database restarts after a crash: the counters of the current second may be lost; the consumer can at worst make up to 20 more calls in that second.
- The database cannot be reached: the call fails with a 500 problem, as any call that needs the database does; it is not let through.
- The replicas' clocks differ: the window is the database's second, so every replica uses the same window.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The service MUST count every authenticated `/v1` call against its consumer (the token's subject) in one store shared by every API instance, before the operation runs.
- **FR-002**: The service MUST refuse a consumer's call when it is the 21st or a later call of that consumer within one whole second of the database clock (`RATE_LIMIT_PER_SECOND`, default 20), with 429, `Retry-After: 1` and a problem document, as NFR-02 says.
- **FR-003**: The count of a call MUST persist even when the call is then refused or fails.
- **FR-004**: The probes `/health` and `/ready` and calls refused for a missing or invalid token MUST NOT be counted.
- **FR-005**: When the counter store cannot be reached, the call MUST fail with a 500 problem and MUST NOT be let through uncounted.
- **FR-006**: The purge MUST delete the counters of seconds older than one minute and report the number deleted in its log entry; it stays idempotent.
- **FR-007**: The counter store MUST hold only the token subject, the second and the number of calls; never a token, an input or a report.
- **FR-008**: `docs/tech.md` MUST describe the shared counter (Request limit) and the null `generation_ms` of a report that timed out while queued (045 R3-1).

### Key Entities

- **Request count**: the number of calls one consumer made to the API in one second of the database clock, kept until a purge runs more than a minute after that second; identified by the consumer's token subject and the second.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: With two instances sharing one database, a consumer sending 21 calls within one second gets exactly 20 answered and 1 refused with 429, however the calls are split.
- **SC-002**: Another consumer's calls in the same second are never refused because of the first consumer's calls.
- **SC-003**: Counting adds no visible delay to acceptance: the acceptance time stays within NFR-10 (p95 under 300 ms) in the existing tests.
- **SC-004**: After the purge runs, no counter older than one minute remains.
- **SC-005**: The API contract, the local stack and the files managed by ai-factory-core are unchanged.

## Assumptions

- Two consumers today, so at most about 40 counted calls per second at their limits (ADR-0003).
- `Retry-After: 1` stays an approximation of the time left in the second, as today.
- Locally the purge runs by hand, so counters accumulate between runs; this is harmless.
- Gate 3 keeps raising the limit for Schemathesis (`tests/contract/overrides.py`).
- Out of scope: deploying replicas (T-05), Redis or a gateway limit (ADR-0003 options 2 and 3), a different limit per consumer.

## Sources *(mandatory)*

| Source | Reference | Used for |
|---|---|---|
| #58 | T-02, epic E5 #57 | scope |
| NFR-02 | docs/requirements/requirements.md (accepted 2026-12-09) | 20 calls per second per consumer, 429 with Retry-After |
| NFR-04, NFR-10 | docs/requirements/requirements.md | why replicas exist; counting must not slow acceptance |
| ADR-0003 | docs/adr/ (accepted 2026-12-10, #61) | the shared PostgreSQL counter, its statement, clean-up, failure and tests |
| ADR-0002 | docs/adr/ | the same database holds the queue; no new infrastructure |
| E5, T-02 | docs/roadmap.md (#57, #58) | the item and its fold-in of 045 R3-1..R3-4 |
| specs/045-async-report-generation/review.md | R3-1, R3-2, R3-3, R3-4 (round 3) | the remarks fixed here |
| US-02 | specs/017-recipe-card-pdf/ (#17) | today's per-instance limiter and its tests |
| PO grilling | round 1 of T-02, 2026-12-10 (coordinator) | the Clarifications |
