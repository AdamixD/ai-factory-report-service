# Review record: 070-blob-report-files

## Round 1 – 2026-12-11 – `4488cf6`

Axes: spec, standards, data

Reviewers: subagent, claude-opus-5-5

| ID | Severity | Axis | Location | Cites | Finding | Status |
|---|---|---|---|---|---|---|
| R1-1 | P1 | data | docs/data-model.md:62 | core ADR-0038 | The `report_file` table definition adds the storage facts to the glossary meaning; `docs/GLOSSARY.md` and `docs/domain-model.md` keep only "The rendered PDF or CSV file of a report, kept until the report expires.", so the logical and conceptual models disagree (also in schema.sql, the package and migration 0006's comments). | open |
| R1-2 | P1 | standards | api/app/generation/service.py:138 | axis-standards 3; spec Edge Cases | Two new error paths have no test: `_discard` logging `report_file_discard_error` when the delete fails, and a store that cannot be reached during a download (500 while getReport keeps working). | open |
| R1-3 | P2 | standards | api/app/core/blob.py:86 | axis-standards 6 | `open` returns the SDK's raw `chunks()` iterator, so a failure on a later part escapes as an unwrapped `AzureError` inside the streaming response, neither a `BlobStoreError` nor logged with the report's ID. | open |
| R1-4 | P2 | data | docs/data-model.md:69 | GR-DATA-015 | The file's content had a structured class on `file_bin`; `blob_name`, the only column that refers to it, has Class `–`, so the package no longer shows that report files hold personal data. | open |
| R1-5 | P3 | standards | api/app/reports/service.py:141 | – | `assert report.file_size_cnt is not None` in application code only narrows the type and disappears under `python -O`. | open |
| R1-6 | P3 | standards | api/tests/test_blob.py:25 | axis-standards 3 | The test asserts `blob_connection_string is None`, which it set itself; its real check is that no `ValidationError` is raised. | open |
| R1-7 | P3 | standards | api/tests/test_purge_reports.py:130 | – | `has_blob` is written twice and `RefusingStore` and `BrokenStore` are near-identical fakes; they belong in a shared test helper. | open |
| R1-8 | P3 | standards | api/pyproject.toml:26 | – | `azure-storage-blob==12.31.1` has no licence and purpose comment like its neighbours. | open |
| R1-9 | P3 | standards | api/app/core/settings.py:45 | – | `blob_account_url` is read by no code until T-05; the field does not say so. | open |
| R1-10 | P3 | spec | api/app/generation/service.py:72 | T010, T016; plan 5, 7 | The tasks and plan say the scripts pass `blob_store()` and `step(sessions, store, clock)`; the code defaults `store` to `blob_store()` instead. | open |
| R1-11 | P3 | spec | api/app/core/blob.py:106 | plan 4 | `delete_container()` and the `report_blob_absent` entry are not among plan decision 4's operations. | open |
| R1-12 | P3 | spec | api/app/generation/service.py:132 | FR-003; Q2 | A failed upload logs `error_type` `BlobStoreError` always; the SDK's own type, which tells an unreachable store from a refused upload, is not logged. | open |
| R1-13 | P3 | spec | specs/070-blob-report-files/plan.md:21 | III | "ADR-0055" without a qualifier; the product has no ADR-0055, the decision is core ADR-0055. | open |
| R1-14 | P3 | spec | api/tests/test_purge_reports.py:143 | AC US3/1 | No test checks `files_deleted` in the `reports_purged` entry. | open |
| R1-15 | P3 | data | specs/070-blob-report-files/plan.md:65 | – | Plan decision 2 and this feature's data-model.md say `varchar(100)`; the Name domain gives `varchar(200)` with a check of 1..100. | open |
| R1-16 | P3 | data | docs/data-model.md:69 | data model convention | The limit `length 1..100` of `blob_name` has no stated origin. | open |
| R1-17 | P3 | data | api/migrations/versions/0006_report_file_blob.py:27 | BR-07 | Dropping the stored files leaves `available` reports without a file, a departure from BR-07 that neither the model nor the migration records. | open |

Verdict: blocked
