# Review record: 045-async-report-generation

## Round 1 – 2026-12-10 – `5a3c28c`

Axes: spec, standards, contract, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R1-1 | P0 | spec | api/app/reports/repository.py:110 | FR-010, AC US4/2 | A report that fails by timeout through `record_timeouts` (the worker's poll, the purge: a crashed worker, no worker, overload) gets no per-report end entry, only the count `reports_timed_out`; and when the purge overtakes a rendering (`Outcome.SKIPPED`) `report_generation_finished` records outcome `skipped` and no or another error code for a report that ended failed with `generation_timeout`. FR-010 asks one entry for every report that ends available or failed; no test covers the timeout paths. | open |
| R1-2 | P1 | data | docs/data-model.md:51 | FR-24, BR-08 | `expiry_ts` is `generation_ts` (when rendering started) + 7 days, but FR-24, BR-08 (docs/domain-model.md:58) and the lifecycle (docs/domain-model.md:87) run the 7 days from when the report became available, so a report expires up to its rendering time early. Base `expiry_ts` on availability, or change BR-08 and FR-24 through af-requirements. | open |
| R1-3 | P1 | spec | docs/data-model.md:45 | FR-21, FR-22; plan IV | The Origins of `report_type_code` (line 45) and `format_code` (line 46) still cite the deprecated FR-01 and FR-02 (also in the generated package and comments), although the plan says deprecated IDs are no longer cited in the touched model and the same diff moved other columns from FR-04 to FR-23. | open |
| R1-4 | P1 | standards | api/app/reports/creation.py:61 | NFR-11, spec FR-001, FR-008 | The input is stored as JSONB, which PostgreSQL refuses with a `\u0000` (SQLSTATE 22P05); the input schemas allow a NUL in free text, so a create that rendered before now fails with 500, and `_data_error` (api/app/core/problems.py:159) handles only 22021, so `unhandled_error` logs the exception whose text holds the bound input. No test sends a NUL. | open |
| R1-5 | P1 | standards | api/tests/test_generation.py:107 | spec FR-002, BR-05 | The test of the template version recorded at acceptance only spies on the argument and calls the real renderer; if a renderer, `pdf.render` or `csv_report.load` ignored the version, it would still pass. No test renders an older version and checks the output. | open |
| R1-6 | P1 | standards | api/tests/test_render_worker.py:57 | spec FR-011 | Graceful stop has no test that fails without it: `stop` is set after the report is available, and nothing checks that `main()` installs the SIGTERM and SIGINT handlers. | open |
| R1-7 | P2 | standards | api/scripts/render_worker.py:41 | NFR-11, FR-008, FR-009 | The worker's engine has no `hide_parameters=True` and a failing step logs `logger.exception("render_worker_step_failed")`: a DBAPI error of the finishing transaction quotes bound parameters such as `file_bin` (the input rendered). That entry is also written after the trace ID was reset, so it has neither the accepting trace ID nor the report ID. | open |
| R1-8 | P2 | spec | specs/045-async-report-generation/tasks.md:50 | NFR-09, SC-002 | T021 is marked done for "a 50-page card" but records 5 and 39 pages, and the automated check uses 5 pages; nothing measures the 50-page bound. | open |
| R1-9 | P3 | contract | specs/045-async-report-generation/plan.md:99 | FR-013 | Plan Decision 9 and T004 call the 409 response `NotReady`; the canon and the router name it `NotAvailable`. | open |
| R1-10 | P3 | standards | api/tests/test_render_worker.py:90 | – | `test_a_failing_step_is_logged_and_the_worker_goes_on` runs with `once=True`, so it cannot show the loop going on after a failing step; run two steps or rename it. | open |
| R1-11 | P3 | standards | api/app/reports/schemas.py:52 | – | `errorCode` is chosen by whether a status was passed (`error_code if status_code else row.error_code`); pass the computed reading explicitly. | open |
| R1-12 | P3 | spec | api/app/reports/creation.py:66 | plan Decision 4 | Plan Decision 4 says `report_accepted` logs ID, type and consumer; the entry has no consumer. | open |
| R1-13 | P3 | spec | api/scripts/purge_reports.py:1 | plan (Source Code) | The plan names the purge script as changed, but its docstring does not mention that the purge now records timeouts and deletes failed records one year after failure. | open |
| R1-14 | P3 | spec | api/app/rendering/pdf.py:26 | plan IV | The touched file still cites the deprecated NFR-05 (now NFR-11). | open |
| R1-15 | P3 | spec | api/tests/test_reports_api.py:301 | AC US3/4 | "Another consumer's report in any state" answers 404: tests cover a queued and an available report, not a generating or a failed one. | open |

Verdict: blocked
