"""Report files in Azure Blob Storage (T-03): report_file keeps the blob's name, not the bytes.

`file_bin` is replaced by `blob_name` (docs/generated/schema.sql) in one step: the files stored so
far are deleted with their rows, so their reports answer a download with 410 like an expired file;
such a report still reads available without a file, a departure from BR-07 recorded in
docs/data-model.md and limited to databases that held reports before this revision.
No release has been deployed, so there is no data to keep (the product owner's T-03 Q1, 2026-12-11);
a later model change on data in production goes expand/contract (GR-DATA-017). The first statement
empties the table, so the Squawk rules ignored below guard against what cannot happen here: dropping
the column is the decision itself (ban-drop-column); a NOT NULL column without a default, a unique
constraint and a check constraint are added to an empty table, with no rows to scan or lock for long
(adding-required-field, disallowed-unique-constraint, constraint-missing-not-valid). Comments follow
docs/generated/schema.sql.

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    "DELETE FROM report_file",
    "-- squawk-ignore ban-drop-column\nALTER TABLE report_file DROP COLUMN file_bin",
    "-- squawk-ignore adding-required-field\nALTER TABLE report_file ADD COLUMN blob_name varchar(200) NOT NULL",
    "-- squawk-ignore disallowed-unique-constraint\n"
    "ALTER TABLE report_file ADD CONSTRAINT ak1_report_file UNIQUE (blob_name)",
    "-- squawk-ignore constraint-missing-not-valid\n"
    "ALTER TABLE report_file ADD CONSTRAINT ck_report_file_blob_name "
    "CHECK (char_length(blob_name) BETWEEN 1 AND 100)",
)
COMMENTS = (
    "COMMENT ON COLUMN report_file.blob_name IS 'Blob Name: Name of the blob in the report files "
    "container that holds the file''s bytes, such as <report_uid>.pdf; the name carries no business "
    "data, its class is the class of the blob it names. The blob holds a formula''s composition or a "
    "configuration''s costs, both business secrets, and is the only copy of them the service keeps; a"
    " recipe card also prints the approver''s name when the consumer sends it, so the blob may hold "
    "an employee''s personal data for the report''s 7 days; the class is personal, the stricter of "
    "the two, and the blob stays a business secret. Class: personal. Rule: the report''s report_uid "
    "(36 characters) and its format_code as extension, so 40 characters, within the limit; deleted "
    "with its blob when the report expires (BR-08).'",
)
DOWNGRADE = (
    "DELETE FROM report_file",
    "ALTER TABLE report_file DROP COLUMN blob_name",
    "ALTER TABLE report_file ADD COLUMN file_bin bytea NOT NULL",
)
DOWNGRADE_COMMENTS = (
    "COMMENT ON COLUMN report_file.file_bin IS 'File Binary: Bytes of the rendered PDF or CSV file; "
    "it shows a formula''s composition or a configuration''s costs, both business secrets, and is the"
    " only copy of them the service keeps. A recipe card also prints the approver''s name when the "
    "consumer sends it, so the file may hold an employee''s personal data for the report''s 7 days; "
    "the class is personal, the stricter of the two, and the file stays a business secret. Class: "
    "personal. Rule: deleted when the report expires (BR-08).'",
)


def upgrade() -> None:
    for statement in (*UPGRADE, *COMMENTS):
        op.execute(statement)


def downgrade() -> None:
    for statement in (*DOWNGRADE, *DOWNGRADE_COMMENTS):
        op.execute(statement)
