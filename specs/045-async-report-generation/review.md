# Review record: 045-async-report-generation

## Round 1 – 2026-12-10 – `5a3c28c`

Axes: spec, standards, contract, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R1-1 | P0 | spec | api/app/reports/repository.py:110 | FR-010, AC US4/2 | A report that fails by timeout through `record_timeouts` (the worker's poll, the purge: a crashed worker, no worker, overload) gets no per-report end entry, only the count `reports_timed_out`; and when the purge overtakes a rendering (`Outcome.SKIPPED`) `report_generation_finished` records outcome `skipped` and no or another error code for a report that ended failed with `generation_timeout`. FR-010 asks one entry for every report that ends available or failed; no test covers the timeout paths. | fixed in `7422a25` |
| R1-2 | P1 | data | docs/data-model.md:51 | FR-24, BR-08 | `expiry_ts` is `generation_ts` (when rendering started) + 7 days, but FR-24, BR-08 (docs/domain-model.md:58) and the lifecycle (docs/domain-model.md:87) run the 7 days from when the report became available, so a report expires up to its rendering time early. Base `expiry_ts` on availability, or change BR-08 and FR-24 through af-requirements. | fixed in `7422a25` |
| R1-3 | P1 | spec | docs/data-model.md:45 | FR-21, FR-22; plan IV | The Origins of `report_type_code` (line 45) and `format_code` (line 46) still cite the deprecated FR-01 and FR-02 (also in the generated package and comments), although the plan says deprecated IDs are no longer cited in the touched model and the same diff moved other columns from FR-04 to FR-23. | fixed in `7422a25` |
| R1-4 | P1 | standards | api/app/reports/creation.py:61 | NFR-11, spec FR-001, FR-008 | The input is stored as JSONB, which PostgreSQL refuses with a `\u0000` (SQLSTATE 22P05); the input schemas allow a NUL in free text, so a create that rendered before now fails with 500, and `_data_error` (api/app/core/problems.py:159) handles only 22021, so `unhandled_error` logs the exception whose text holds the bound input. No test sends a NUL. | fixed in `7422a25` |
| R1-5 | P1 | standards | api/tests/test_generation.py:107 | spec FR-002, BR-05 | The test of the template version recorded at acceptance only spies on the argument and calls the real renderer; if a renderer, `pdf.render` or `csv_report.load` ignored the version, it would still pass. No test renders an older version and checks the output. | fixed in `7422a25` |
| R1-6 | P1 | standards | api/tests/test_render_worker.py:57 | spec FR-011 | Graceful stop has no test that fails without it: `stop` is set after the report is available, and nothing checks that `main()` installs the SIGTERM and SIGINT handlers. | fixed in `7422a25` |
| R1-7 | P2 | standards | api/scripts/render_worker.py:41 | NFR-11, FR-008, FR-009 | The worker's engine has no `hide_parameters=True` and a failing step logs `logger.exception("render_worker_step_failed")`: a DBAPI error of the finishing transaction quotes bound parameters such as `file_bin` (the input rendered). That entry is also written after the trace ID was reset, so it has neither the accepting trace ID nor the report ID. | fixed in `7422a25` |
| R1-8 | P2 | spec | specs/045-async-report-generation/tasks.md:50 | NFR-09, SC-002 | T021 is marked done for "a 50-page card" but records 5 and 39 pages, and the automated check uses 5 pages; nothing measures the 50-page bound. | fixed in `7422a25` |
| R1-9 | P3 | contract | specs/045-async-report-generation/plan.md:99 | FR-013 | Plan Decision 9 and T004 call the 409 response `NotReady`; the canon and the router name it `NotAvailable`. | fixed in `7422a25` |
| R1-10 | P3 | standards | api/tests/test_render_worker.py:90 | – | `test_a_failing_step_is_logged_and_the_worker_goes_on` runs with `once=True`, so it cannot show the loop going on after a failing step; run two steps or rename it. | fixed in `7422a25` |
| R1-11 | P3 | standards | api/app/reports/schemas.py:52 | – | `errorCode` is chosen by whether a status was passed (`error_code if status_code else row.error_code`); pass the computed reading explicitly. | fixed in `7422a25` |
| R1-12 | P3 | spec | api/app/reports/creation.py:66 | plan Decision 4 | Plan Decision 4 says `report_accepted` logs ID, type and consumer; the entry has no consumer. | fixed in `7422a25` |
| R1-13 | P3 | spec | api/scripts/purge_reports.py:1 | plan (Source Code) | The plan names the purge script as changed, but its docstring does not mention that the purge now records timeouts and deletes failed records one year after failure. | fixed in `7422a25` |
| R1-14 | P3 | spec | api/app/rendering/pdf.py:26 | plan IV | The touched file still cites the deprecated NFR-05 (now NFR-11). | fixed in `7422a25` |
| R1-15 | P3 | spec | api/tests/test_reports_api.py:301 | AC US3/4 | "Another consumer's report in any state" answers 404: tests cover a queued and an available report, not a generating or a failed one. | fixed in `7422a25` |

Verdict: blocked

## Round 2 – 2026-12-10 – `7422a25`

Axes: spec, standards, contract, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R2-1 | P1 | standards | api/tests/test_recipe_cards_api.py:102 | FR-24, BR-08, spec FR-002 | The expiry is now 7 days after the report became available, but no test fails if it went back to the generation time: the loosened check `7 days <= expiryTs - generationTs < 7 days + 1 min` (also api/tests/test_bills_of_materials_api.py:80) passes for `generationTs + 7 days` too. A step with a clock that moves on during rendering could check `expiry_ts == finished_at + 7 days`. | fixed in `fa44ac5` |
| R2-2 | P1 | standards | api/app/generation/service.py:73 | spec FR-009, NFR-11 | The new `report_generation_aborted` entry (accepting trace ID and report ID when a step fails after the claim) and the worker engine's `hide_parameters=True` (api/scripts/render_worker.py:41) have no test: none fails the finishing transaction and checks the entry's trace ID and `report_uid` and that no entry quotes the input. | fixed in `fa44ac5` |
| R2-3 | P3 | spec | docs/tech.md:54 | II | The Logs list of the Asynchronous generation row omits the new events `report_generation_discarded` and `report_generation_aborted`, and says only the worker's engine hides SQL parameters although the API engine (api/app/core/db.py) now does too. | fixed in `fa44ac5` |
| R2-4 | P3 | spec | api/app/reports/creation.py:133 | FR-010 | `log_timeouts` writes `queue_ms: null` for a report that timed out while generating (its rendering start is not stored); neither the spec nor the plan says the queue time may be null. | fixed in `fa44ac5` |
| R2-5 | P3 | standards | api/scripts/purge_reports.py:6 | – | The reworded docstring line is 158 characters long, over the line length of 110. | carried: R3-2 |
| R2-6 | P3 | standards | api/tests/test_generation.py:236 | – | `test_rendering_logs_carry_the_accepting_trace_id_and_the_times_but_no_input` repeats the handler set-up the new helper `captured` provides. | fixed in `fa44ac5` |

Verdict: blocked

## Round 3 – 2026-12-10 – `fa44ac5`

Axes: spec, standards

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R3-1 | P3 | spec | specs/045-async-report-generation/spec.md:117 | FR-010 | The amended FR-010 names null times only for a report that timed out while generating, but `log_timeouts` (api/app/reports/creation.py:134) also logs `generation_ms` null for one that timed out while queued; plan.md:87-88 and docs/tech.md:54 describe the null only for `queue_ms`. | fixed in `3c10536` (T-02, #58) |
| R3-2 | P3 | standards | api/scripts/purge_reports.py:7 | – | The rewrapped docstring line 7 is now 159 characters, over the line length of 110 (R2-5). | fixed in `3c10536` (T-02, #58) |
| R3-3 | P3 | standards | api/tests/test_generation.py:353 | – | The f-string in `Everything.emit` is 140 characters, over the line length of 110; build the exception text in a local variable first. | fixed in `3c10536` (T-02, #58) |
| R3-4 | P3 | standards | api/tests/test_generation.py:345 | – | The comment says `ck_report_file_name` refuses the long file name, but the column is `varchar(200)`, so PostgreSQL refuses it as too long before the check runs. | fixed in `3c10536` (T-02, #58) |

Verdict: pass with remarks
