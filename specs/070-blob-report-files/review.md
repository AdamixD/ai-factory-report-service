# Review record: 070-blob-report-files

## Round 1 – 2026-12-11 – `4488cf6`

Axes: spec, standards, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R1-1 | P1 | data | docs/data-model.md:62 | core ADR-0038 | The `report_file` table definition adds the storage facts to the glossary meaning; `docs/GLOSSARY.md` and `docs/domain-model.md` keep only "The rendered PDF or CSV file of a report, kept until the report expires.", so the logical and conceptual models disagree (also in schema.sql, the package and migration 0006's comments). | fixed in `4e1fa8b` |
| R1-2 | P1 | standards | api/app/generation/service.py:138 | axis-standards 3; spec Edge Cases | Two new error paths have no test: `_discard` logging `report_file_discard_error` when the delete fails, and a store that cannot be reached during a download (500 while getReport keeps working). | fixed in `4e1fa8b` |
| R1-3 | P2 | standards | api/app/core/blob.py:86 | axis-standards 6 | `open` returns the SDK's raw `chunks()` iterator, so a failure on a later part escapes as an unwrapped `AzureError` inside the streaming response, neither a `BlobStoreError` nor logged with the report's ID. | fixed in `4e1fa8b` |
| R1-4 | P2 | data | docs/data-model.md:69 | GR-DATA-015 | The file's content had a structured class on `file_bin`; `blob_name`, the only column that refers to it, has Class `–`, so the package no longer shows that report files hold personal data. | fixed in `4e1fa8b` |
| R1-5 | P3 | standards | api/app/reports/service.py:141 | – | `assert report.file_size_cnt is not None` in application code only narrows the type and disappears under `python -O`. | fixed in `4e1fa8b` |
| R1-6 | P3 | standards | api/tests/test_blob.py:25 | axis-standards 3 | The test asserts `blob_connection_string is None`, which it set itself; its real check is that no `ValidationError` is raised. | fixed in `4e1fa8b` |
| R1-7 | P3 | standards | api/tests/test_purge_reports.py:130 | – | `has_blob` is written twice and `RefusingStore` and `BrokenStore` are near-identical fakes; they belong in a shared test helper. | fixed in `4e1fa8b` |
| R1-8 | P3 | standards | api/pyproject.toml:26 | – | `azure-storage-blob==12.31.1` has no licence and purpose comment like its neighbours. | fixed in `4e1fa8b` |
| R1-9 | P3 | standards | api/app/core/settings.py:45 | – | `blob_account_url` is read by no code until T-05; the field does not say so. | fixed in `4e1fa8b` |
| R1-10 | P3 | spec | api/app/generation/service.py:72 | T010, T016; plan 5, 7 | The tasks and plan say the scripts pass `blob_store()` and `step(sessions, store, clock)`; the code defaults `store` to `blob_store()` instead. | fixed in `4e1fa8b` |
| R1-11 | P3 | spec | api/app/core/blob.py:106 | plan 4 | `delete_container()` and the `report_blob_absent` entry are not among plan decision 4's operations. | fixed in `4e1fa8b` |
| R1-12 | P3 | spec | api/app/generation/service.py:132 | FR-003; Q2 | A failed upload logs `error_type` `BlobStoreError` always; the SDK's own type, which tells an unreachable store from a refused upload, is not logged. | fixed in `4e1fa8b` |
| R1-13 | P3 | spec | specs/070-blob-report-files/plan.md:21 | III | "ADR-0055" without a qualifier; the product has no ADR-0055, the decision is core ADR-0055. | fixed in `4e1fa8b` |
| R1-14 | P3 | spec | api/tests/test_purge_reports.py:143 | AC US3/1 | No test checks `files_deleted` in the `reports_purged` entry. | fixed in `4e1fa8b` |
| R1-15 | P3 | data | specs/070-blob-report-files/plan.md:65 | – | Plan decision 2 and this feature's data-model.md say `varchar(100)`; the Name domain gives `varchar(200)` with a check of 1..100. | fixed in `4e1fa8b` |
| R1-16 | P3 | data | docs/data-model.md:69 | data model convention | The limit `length 1..100` of `blob_name` has no stated origin. | fixed in `4e1fa8b` |
| R1-17 | P3 | data | api/migrations/versions/0006_report_file_blob.py:27 | BR-07 | Dropping the stored files leaves `available` reports without a file, a departure from BR-07 that neither the model nor the migration records. | fixed in `4e1fa8b` |

Verdict: blocked

## Round 2 – 2026-12-11 – `4e1fa8b`

Axes: spec, standards, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R2-1 | P1 | standards | api/app/reports/service.py:101 | axis-standards 3; II | `_logged`, which docs/tech.md describes (a store failing after the answer started logs `report_file_stream_error` with the report ID and the SDK's type, then re-raises), has no test; only `_parts` is tested (also found on the spec axis). | fixed in `e0608cb` |
| R2-2 | P2 | standards | api/app/reports/service.py:153 | GR-LOG-004 | The broken-row check (`file_size_cnt is None`) raises `ReportFileMissing` without a log entry naming the report, unlike the other path. | fixed in `e0608cb` |
| R2-3 | P2 | data | docs/data-model.md:73 | GR-DATA-015; core ADR-0093 | `blob_name`'s class is only `personal` although its definition says the blob is also a business secret; GR-DATA-015 lists every class: `personal, confidential` (also in migration 0006's comment, schema.sql, model.json and this feature's data-model.md). | fixed in `e0608cb` |
| R2-4 | P3 | standards | api/tests/test_generation.py:430 | – | The new discard test declares `monkeypatch` and never uses it. | fixed in `e0608cb` |
| R2-5 | P3 | standards | api/tests/test_generation.py:479 | – | The comment `# a put would fail as generation_failed` hangs after the closing parenthesis of a split assertion. | fixed in `e0608cb` |
| R2-6 | P3 | spec | specs/070-blob-report-files/plan.md:94 | plan 6 | Plan decision 6 does not name the stream wrapper and its log, nor the broken-row guard. | fixed in `e0608cb` |
| R2-7 | P3 | spec | specs/070-blob-report-files/plan.md:65 | plan 2 | Plan decision 2 still says "the comments of `schema.sql`"; migration 0006 now writes only the column comment. | fixed in `e0608cb` |

Verdict: blocked

## Round 3 – 2026-12-11 – `e0608cb`

Axes: spec, standards, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R3-1 | P3 | spec | specs/070-blob-report-files/plan.md:59 | plan 1 | Plan decision 1 still gives `blob_name` class `–` and moves the file's class into the table's description; the model gives the column `personal, confidential` in its definition. | deferred: #74 |
| R3-2 | P3 | standards | api/tests/test_blob.py:21 | – | The test of `_logged`, a private helper of `app.reports.service`, sits in the blob store's test module; it belongs with the other `report_file_*` log tests in `api/tests/test_reports_api.py`. | deferred: #74 |
| R3-3 | P3 | standards | api/tests/test_reports_api.py:395 | GR-ERR-004 | The broken-row test checks only `report_uid` of `report_file_missing`, not the ERROR level and the bare problem its sibling checks. | deferred: #74 |

Verdict: pass with remarks
