# Data model change: report_file

The logical model is `docs/data-model.md` (af-derive-model); this is the change of this feature.

## report_file (Report File, technical, subject area Reports)

| Column | Before | After |
|---|---|---|
| report_key | Surrogate Key, PK, FK to report (cascade) | unchanged |
| file_bin | Binary, not null, class personal, rule: deleted when the report expires (BR-08) | removed |
| blob_name | – | Name, not null, AK1, length 1..100; the blob in the report files container that holds the file's bytes, `<reportId>.<extension>`; classes personal, confidential, those of the blob it names (GR-DATA-015) |
| audit_create_ts, audit_create_by_consumer_key | audit create columns | unchanged |

The file's bytes, personal and confidential, live in the blob; the rule "deleted when the
report expires (BR-08)" applies to the row and its blob together (the purge deletes both). The table's
definition stays the glossary's; the model's introduction and the column's definition say where the
bytes live.

## Blob (outside the database)

- Container: `BLOB_CONTAINER` (default `report-files`), private.
- Name: `<report.report_uid>.<report.format_code>`, for example `3f2c…9a.pdf`.
- Content type: the format's media type (`application/pdf`, `text/csv`).
- Lifetime: from the worker's upload until the purge deletes it with the row at expiry; T-05's
  lifecycle rule is a safety net.

## Migration 0006

`DELETE FROM report_file`; drop `file_bin`; add `blob_name varchar(200) NOT NULL` (the Name domain)
with `ak1_report_file`, the check of length 1..100 and the comment of `docs/generated/schema.sql`. One step
(the PO's Q1).
