# Review record: 027-report-metadata-download

## Round 1 – 2026-12-09 – `1409238`

Axes: spec, standards, contract

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R1-1 | P1 | standards | api/scripts/purge_reports.py:40 | FR-13 | The purge command's failure path (log `reports_purge_failed`, exit 1), promised by its docstring and docs/tech.md, has no test. | fixed in `5de6d86` |
| R1-2 | P2 | standards | api/app/reports/service.py:72 | – | Each read takes the time twice (`_readable` and `get`/`file`); a report crossing its one-year boundary between them reaches `from_row` with status `deleted` and answers 500 instead of 404. Take `now` once per read. | fixed in `5de6d86` |
| R1-3 | P2 | contract | contracts/openapi.yaml:4 | axis-contract item 2 | The canon gains a 422 response, a response header and a component, an addition, but `info.version` goes 0.1.1 → 0.1.2 (patch) instead of 0.2.0. | fixed in `5de6d86` |
| R1-4 | P3 | contract | contracts/openapi.yaml:191 | FR-13 | The `Gone` response says the file "was deleted", but 410 answers from `expiryTs` on, before the purge deletes the file. | fixed in `5de6d86` |
| R1-5 | P3 | spec | api/tests/test_rate_limit.py:69 | AC US4/1 | Only `downloadReportFile` gets the 21st request; no test shows `getReport` refusing the excess. | fixed in `5de6d86` |
| R1-6 | P3 | spec | api/tests/test_reports_api.py:931 | spec Edge Cases | The 422 test checks neither the `errors[]` pointer `/reportId` nor the `/file` operation. | fixed in `5de6d86` |
| R1-7 | P3 | spec | api/tests/test_reports_api.py:873 | AC US2/3 | No request to these operations uses an invalid token (401). | fixed in `5de6d86` |
| R1-8 | P3 | spec | api/app/reports/schemas.py:30 | plan.md Project Structure | `schemas.py` changes (`from_row` gains `status_code`) but neither the plan nor tasks.md names it. | fixed in `5de6d86` |

Verdict: blocked

## Round 2 – 2026-12-09 – `5de6d86`

Axes: spec, standards, contract

Reviewers: subagent, claude-opus-5-5

No findings.

Verdict: pass
