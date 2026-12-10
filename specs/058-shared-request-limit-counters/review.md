# Review record: 058-shared-request-limit-counters

Folded-in remarks (roadmap T-02): R3-1, R3-2, R3-3 and R3-4 of
`specs/045-async-report-generation/review.md`, open there, are fixed in `3c10536` (R3-1 in
docs/tech.md, R3-2 in api/scripts/purge_reports.py, R3-3 and R3-4 in api/tests/test_generation.py);
045's directory stays unchanged (constitution II).

## Round 1 – 2026-12-10 – `662cfd6`

Axes: spec, standards, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R1-1 | P2 | data | docs/data-model.md:91 | ADR-0003 | The rule of `window_ts` ("deleted by the purge one minute after it"), the domain model's "about a minute after its second" and the definition "kept only while the request limit needs it" read as continuous clean-up; the purge deletes only when it runs (by hand today, hourly from T-05), so a row can stay an hour or longer. | fixed in `3d4917b` |
| R1-2 | P2 | spec | docs/data-model.md:83 | spec Clarifications, plan decision 1 | The Clarification and plan decision 1 say the table's definition states that it is unlogged (and that its rows live about a minute); the `request_cnt` definition, its table comment and migration 0005's comment do not, only the model's introduction does. | fixed in `3d4917b` |
| R1-3 | P2 | spec | api/.env.example:5 | II | The comment of `RATE_LIMIT_PER_SECOND` still says "counted in the memory of each instance". | fixed in `3d4917b` |
| R1-4 | P2 | standards | api/app/request_limit/repository.py:24 | core US-32 | `count_call` resolves the system user with its own subquery instead of `app.core.audit`; a missing system user gives a NOT NULL error instead of `AuditError`, and the test asserts the key `1` instead of resolving the system user. | fixed in `3d4917b` |
| R1-5 | P3 | data | docs/GLOSSARY.md:22 | ADR-0003 | The concept and table definitions say "the service's clock", the column definitions and ADR-0003 "the database clock". | fixed in `3d4917b` |
| R1-6 | P3 | spec | api/tests/test_rate_limit.py:196 | AC US2/1 | The test accepts 200 or 503 for `/ready`, so AC US2/1 ("each answers 200") is only partly checked. | fixed in `3d4917b` |
| R1-7 | P3 | standards | api/tests/test_rate_limit.py:175 | – | The second half of the refused-call test runs outside `in_one_second`: its calls can span two seconds, the window shift can then collide with `ak1_request_cnt`, and the 429 before the shift is not asserted. | fixed in `3d4917b` |
| R1-8 | P3 | standards | api/app/core/rate_limit.py:49 | – | A docstring line is 111 characters, over the line length of 110. | fixed in `3d4917b` |
| R1-9 | P3 | standards | docs/data-model.md:92 | – | The `call_cnt` rule fixes the limit at 20, which `RATE_LIMIT_PER_SECOND` configures (also in migration 0005 and schema.sql). | fixed in `3d4917b` |

Verdict: pass with remarks

## Round 2 – 2026-12-10 – `3d4917b`

Axes: spec, standards, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R2-1 | P1 | standards | api/app/core/rate_limit.py:55 | T005; spec Clarifications | The dependency now resolves and caches the creator of every count (`app.state.system_user_key`), but no test checks the creator of a count stored through the API; the repository test compares `system_user_key` with the same computation, so a wrong or wrongly cached key would pass every test. | fixed in `8518467` |
| R2-2 | P3 | standards | api/tests/test_rate_limit.py:185 | – | The window shift runs inside the burst that `in_one_second` retries: after the shift the subject always has two seconds, so a failing final assertion is retried as a crossed second and ends as "three bursts in a row crossed a second", hiding the real failure. | fixed in `8518467` |
| R2-3 | P3 | spec | specs/058-shared-request-limit-counters/spec.md:93 | plan decision 1 | The spec's Key Entities entry keeps the old definition ("the service's clock, kept only while the request limit needs it"); the glossary, models and plan now say the database clock and the first purge more than a minute after the second. | fixed in `8518467` |

Verdict: blocked

## Round 3 – 2026-12-10 – `8518467`

Axes: spec, standards

Reviewers: subagent, claude-opus-5-5

No findings.

Verdict: pass
