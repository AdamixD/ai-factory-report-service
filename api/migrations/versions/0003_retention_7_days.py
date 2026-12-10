"""Retention of 7 days after a report became available (US-07: FR-24, BR-08; spec Q1, Q2).

Every stored report expires 7 days after its generation time, the moment it became available,
instead of 30 days; the comments of report.generation_ts, report.expiry_ts and report_file.file_bin
follow docs/generated/schema.sql. The upgrade deletes nothing and changes no stored status: a report
whose new expiry time is already past is answered as expired (410) from now on, and the next purge
deletes its file (scripts/purge_reports.py). A changed row records the system user and the time of
the migration in its audit columns, as the purge does (app/core/audit.py). No column, key or
constraint changes; the check expiry_ts > generation_ts holds before and after.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SEVEN_DAYS = (
    "UPDATE report SET expiry_ts = generation_ts + interval '7 days', audit_update_ts = now(), "
    "audit_update_by_consumer_key = (SELECT consumer_key FROM consumer WHERE subject_id = 'system') "
    "WHERE expiry_ts <> generation_ts + interval '7 days'"
)
# Only a report still stored as available gets its 30 days back: an expired one may have lost its
# file to the purge and must not look available again.
THIRTY_DAYS = (
    "UPDATE report SET expiry_ts = generation_ts + interval '30 days', audit_update_ts = now(), "
    "audit_update_by_consumer_key = (SELECT consumer_key FROM consumer WHERE subject_id = 'system') "
    "WHERE report_status_code = 'available' AND expiry_ts <> generation_ts + interval '30 days'"
)

COMMENTS_7_DAYS = (
    "COMMENT ON COLUMN report.generation_ts IS 'Generation Timestamp: When the report was rendered and "
    "became available, printed on it; its retention runs from this moment.'",
    "COMMENT ON COLUMN report.expiry_ts IS 'Expiry Timestamp: When the report''s file is deleted; one "
    "year later its record is deleted too. Rule: 7 days after generation_ts, when the report became "
    "available (BR-08).'",
    "COMMENT ON COLUMN report_file.file_bin IS 'File Binary: Bytes of the rendered PDF or CSV file; "
    "it shows a formula''s composition or a configuration''s costs, both business secrets, and is "
    "the only copy of them the service keeps. A recipe card also prints the approver''s name when "
    "the consumer sends it, so the file may hold an employee''s personal data for the report''s 7 "
    "days; the class is personal, the stricter of the two, and the file stays a business secret. "
    "Class: personal. Rule: deleted when the report expires (BR-08).'",
)
COMMENTS_30_DAYS = (
    "COMMENT ON COLUMN report.generation_ts IS 'Generation Timestamp: When the report was generated, "
    "printed on it.'",
    "COMMENT ON COLUMN report.expiry_ts IS 'Expiry Timestamp: When the report''s file is deleted; one "
    "year later its record is deleted too. Rule: 30 days after generation_ts (BR-08).'",
    "COMMENT ON COLUMN report_file.file_bin IS 'File Binary: Bytes of the rendered PDF or CSV file; "
    "it shows a formula''s composition or a configuration''s costs, both business secrets, and is "
    "the only copy of them the service keeps. A recipe card also prints the approver''s name when "
    "the consumer sends it, so the file may hold an employee''s personal data for the report''s 30 "
    "days; the class is personal, the stricter of the two, and the file stays a business secret. "
    "Class: personal. Rule: deleted when the report expires (BR-08).'",
)


def upgrade() -> None:
    op.execute(SEVEN_DAYS)
    for comment in COMMENTS_7_DAYS:
        op.execute(comment)


def downgrade() -> None:
    op.execute(THIRTY_DAYS)
    for comment in COMMENTS_30_DAYS:
        op.execute(comment)
