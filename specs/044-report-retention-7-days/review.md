# Review record: 044-report-retention-7-days

## Round 1 – 2026-12-10 – `830810b`

Axes: spec, standards, contract, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R1-1 | P2 | data | api/migrations/versions/0003_retention_7_days.py:24 | – | The upgrade and the downgrade change `report.expiry_ts` in stored rows but leave `audit_update_ts` and `audit_update_by_consumer_key` as they were, although the data model defines `audit_update_ts` as when the row was last changed; set them (for example to the system user the purge uses) or say that migrations do not. | fixed in `da7840b` |
| R1-2 | P3 | contract | contracts/openapi.yaml:102 | – | FR-24 took FR-13's place in the `x-fr` of getReport and downloadReportFile (line 133), so the lists are no longer in ascending order like every other `x-fr` of the canon; put FR-24 after FR-19. | fixed in `da7840b` |
| R1-3 | P3 | data | docs/data-model.md:60 | plan Decision 4 (T001) | `report_file.file_bin` now says "for the report's 7 days" but its Origin still cites the superseded SRC-02@v1 §3.3 and neither FR-24 nor SRC-02@v2 §4.1; cite SRC-02@v2 §3.3, FR-24 and regenerate. | fixed in `da7840b` |
| R1-4 | P3 | data | docs/data-model.md:45 | US-06 (#45) | `report_status_code` now cites FR-24 next to the dropped BR-06, and its definition still says a report has no pending or failed state; US-06 plans the states, so not a defect of this change. | carried: R2-3 |
| R1-5 | P3 | standards | api/tests/test_retention_migration.py:33 | – | The test imports `create` and `token` from another test module and copies its `issuer` and `api` fixtures; shared helpers belong in a helper module so test modules stay independent. | fixed in `da7840b` |
| R1-6 | P3 | standards | api/tests/test_purge_reports.py:169 | – | `add(sessions, NOW - timedelta(days=7) + RETENTION)` is `add(sessions, NOW)`: the helper takes an expiry and subtracts RETENTION again, so the case repeats `expired_now`; a helper taking the generation time would state "generated 7 days before the run" directly. | fixed in `da7840b` |
| R1-7 | P3 | standards | docs/data-model.md:6 | – | The edited introduction line is 144 characters long while the paragraph wraps at about 100. | fixed in `da7840b` |

Verdict: pass with remarks

## Round 2 – 2026-12-10 – `da7840b`

Axes: spec, standards, contract, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R2-1 | P2 | spec | specs/044-report-retention-7-days/plan.md:54 | plan Decision 3 (T009) | The migration now records the system user in the audit columns (R1-1), but plan Decision 3 still says the audit columns are not touched and T009 does not mention them. | fixed in `2fc91f7` |
| R2-2 | P2 | standards | api/migrations/versions/0003_retention_7_days.py:32 | – | The downgrade also sets the audit columns to the system user, but no test covers it; removing those assignments from the downgrade would fail no test. | fixed in `2fc91f7` |
| R2-3 | P3 | data | docs/data-model.md:45 | US-06 (#45) | `report_status_code` cites FR-24 next to the dropped BR-06, and its definition still says a report has no pending or failed state; US-06 plans the states, so not a defect of this change. | carried: R3-1 |

Verdict: pass with remarks

## Round 3 – 2026-12-10 – `2fc91f7`

Axes: spec, standards

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R3-1 | P3 | data | docs/data-model.md:45 | US-06 (#45) | `report_status_code` cites FR-24 next to the dropped BR-06, and its definition still says a report has no pending or failed state; US-06 plans the states, so not a defect of this change. | open |

Verdict: pass with remarks

## Round 4 – 2026-12-10 – `41d808f`

Kind: technical – ci: CI API database failed on an unclosed socket (ResourceWarning, filterwarnings error) left by a migration engine that was not disposed when a migration failed.

Scope: narrow

Axes: spec, standards

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R4-1 | P3 | spec | api/migrations/env.py:62 | specs/044-report-retention-7-days/plan.md, tasks.md | Neither plan.md nor tasks.md names api/migrations/env.py or the change to it (dispose the migration engine in a finally block); it supports running the feature's migrations, but no task records it. | open |

Verdict: pass with remarks
