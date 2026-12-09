"""The comment of report_file.file_bin as in docs/generated/schema.sql: class personal (US-05, CR-002).

A recipe card may print the approver's name, so the stored file may hold an employee's personal
data for the report's 30 days. Only the comment changes; no column, key or data.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERSONAL = (
    "COMMENT ON COLUMN report_file.file_bin IS 'File Binary: Bytes of the rendered PDF or CSV file; "
    "it shows a formula''s composition or a configuration''s costs, both business secrets, and is "
    "the only copy of them the service keeps. A recipe card also prints the approver''s name when "
    "the consumer sends it, so the file may hold an employee''s personal data for the report''s 30 "
    "days; the class is personal, the stricter of the two, and the file stays a business secret. "
    "Class: personal. Rule: deleted when the report expires (BR-08).'"
)
CONFIDENTIAL = (
    "COMMENT ON COLUMN report_file.file_bin IS 'File Binary: Bytes of the rendered PDF or CSV file; "
    "it shows a formula''s composition or a configuration''s costs, both business secrets, and is "
    "the only copy of them the service keeps. Class: confidential. Rule: deleted when the report "
    "expires (BR-08).'"
)


def upgrade() -> None:
    op.execute(PERSONAL)


def downgrade() -> None:
    op.execute(CONFIDENTIAL)
