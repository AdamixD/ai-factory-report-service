"""Asynchronous generation (US-06: FR-21..FR-25, FR-27, NFR-11, NFR-12; ADR-0002).

A report now exists from its acceptance: `acceptance_ts` (set to `generation_ts` for every stored
report, which was accepted and rendered in one request), the states queued, generating and failed,
`error_code` and `failure_ts` of a failed report, and `generation_ts`, `expiry_ts`, `file_size_cnt`
null until a report is rendered. `report_input` holds a queued or generating report's input and the
accepting request's trace ID. Comments follow docs/generated/schema.sql. The service is not in
production yet (DocGen 1.x cutover 31.03.2027), so the columns change in one step rather than by
expand and contract (GR-DATA-017). The downgrade deletes the reports that 0.4.x cannot represent
(queued, generating, failed) before it restores the NOT NULL columns.

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Squawk's rules for live tables are ignored statement by statement: no client depends on the
# dropped NOT NULLs and defaults yet (the service is not in production; contract 0.5.0 makes the
# columns nullable for every consumer at once), and the report table is small, so validating a
# check in the migration's transaction blocks it only briefly.
UPGRADE = (
    # A column with a constant default needs no table rewrite; every stored report was rendered in
    # the request that accepted it, so it was accepted at its generation time.
    "ALTER TABLE report ADD COLUMN acceptance_ts timestamp with time zone DEFAULT now() NOT NULL",
    "UPDATE report SET acceptance_ts = generation_ts",
    "-- squawk-ignore ban-drop-default\nALTER TABLE report ALTER COLUMN acceptance_ts DROP DEFAULT",
    "ALTER TABLE report ADD COLUMN error_code varchar(20)",
    "ALTER TABLE report ADD COLUMN failure_ts timestamp with time zone",
    "-- squawk-ignore ban-drop-not-null\nALTER TABLE report ALTER COLUMN generation_ts DROP NOT NULL",
    "-- squawk-ignore ban-drop-not-null\nALTER TABLE report ALTER COLUMN expiry_ts DROP NOT NULL",
    "-- squawk-ignore ban-drop-not-null\nALTER TABLE report ALTER COLUMN file_size_cnt DROP NOT NULL",
    "-- squawk-ignore ban-drop-constraint\nALTER TABLE report DROP CONSTRAINT ck_report_report_status_code",
    "ALTER TABLE report ADD CONSTRAINT ck_report_report_status_code CHECK "
    "(report_status_code IN ('queued', 'generating', 'available', 'failed', 'expired')) NOT VALID",
    "-- squawk-ignore constraint-missing-not-valid\n"
    "ALTER TABLE report VALIDATE CONSTRAINT ck_report_report_status_code",
    "ALTER TABLE report ADD CONSTRAINT ck_report_error_code CHECK "
    "(error_code IN ('generation_timeout', 'file_too_large', 'generation_failed')) NOT VALID",
    "-- squawk-ignore constraint-missing-not-valid\n"
    "ALTER TABLE report VALIDATE CONSTRAINT ck_report_error_code",
)
REPORT_INPUT = (
    "CREATE TABLE report_input (\n    report_key bigint NOT NULL,\n    input_json jsonb NOT NULL,\n    trace_id varchar(100) NOT NULL,\n    audit_create_ts timestamp with time zone DEFAULT now() NOT NULL,\n    audit_create_by_consumer_key bigint NOT NULL,\n    CONSTRAINT pk_report_input PRIMARY KEY (report_key),\n    CONSTRAINT ck_report_input_trace_id CHECK (trace_id ~ '^[0-9a-f]{32}$')\n)",
    "ALTER TABLE report_input ADD CONSTRAINT fk_report_report_input FOREIGN KEY (report_key) REFERENCES report (report_key) ON DELETE CASCADE",
    "ALTER TABLE report_input ADD CONSTRAINT fk_consumer_report_input_audit_create_by FOREIGN KEY (audit_create_by_consumer_key) REFERENCES consumer (consumer_key) ON DELETE RESTRICT",
    "CREATE INDEX if1_report_input ON report_input (report_key)",
    "CREATE INDEX if2_report_input ON report_input (audit_create_by_consumer_key)",
)
COMMENTS_UP = (
    "COMMENT ON TABLE report IS 'Report: One document of one report type, accepted at a consumer''s request, rendered asynchronously and kept for a limited time.'",
    "COMMENT ON COLUMN report.template_version_num IS 'Template Version Number: Number of the template version current when the report was accepted, which renders it and is printed in its footer; versions start at 1.'",
    "COMMENT ON COLUMN report.acceptance_ts IS 'Acceptance Timestamp: When the service accepted the report''s valid input and answered 202; the report''s generation time bound of 120 seconds runs from it.'",
    "COMMENT ON COLUMN report.report_status_code IS 'Report Status Code: Stage of the report in its lifecycle as last recorded: queued from its acceptance, generating while a worker renders it, then available or failed; an available report becomes expired when its file is deleted. A read computes the current stage from the times, so a queued or generating report past its time bound reads failed and an available one past its expiry reads expired. Validation rule: Report Status.'",
    "COMMENT ON COLUMN report.generation_ts IS 'Generation Timestamp: When rendering of the report started, the time printed on it; the report became available a few seconds later, when its file was stored; null while the report is queued or generating and for a failed report. Rule: null exactly until the report is rendered (BR-07).'",
    "COMMENT ON COLUMN report.expiry_ts IS 'Expiry Timestamp: When the report''s file is deleted, 7 days after the report became available; one year later its record is deleted too; null until the report is rendered. Rule: 7 days after the report became available, when its file was stored a few seconds after generation_ts, and null exactly when generation_ts is null (BR-08).'",
    "COMMENT ON COLUMN report.page_cnt IS 'Page Count: Number of pages of a rendered PDF report; null for a CSV report, which has no pages, and until the report is rendered. Rule: null exactly when format_code is csv or the report is not rendered (BR-07).'",
    "COMMENT ON COLUMN report.file_name IS 'File Name: Name the file is downloaded under, such as KN-07_v3.pdf, derived from the input at acceptance.'",
    "COMMENT ON COLUMN report.file_size_cnt IS 'File Size Count: Size of the report file in bytes, at most 10 MB, checked before the file is stored; null until the report is rendered and for a failed report. Rule: null exactly until the report is rendered (BR-07).'",
    "COMMENT ON COLUMN report.error_code IS 'Error Code: Why the report failed; null unless the report is failed. Validation rule: Report Error. Rule: not null exactly when the report is failed (FR-25).'",
    "COMMENT ON COLUMN report.failure_ts IS 'Failure Timestamp: When the report failed: when its rendering ended in an error, or its acceptance time plus the time bound for a timeout; null unless the report is failed; not shown in the API. Rule: not null exactly when the report is failed; its record is deleted one year later (BR-08).'",
    "COMMENT ON TABLE report_input IS 'Report Input: The input a consumer sent to create one report, kept only while the report is queued or generating, with the trace ID of the request that accepted it.'",
    "COMMENT ON COLUMN report_input.report_key IS 'Report Key: The report rendered from this input.'",
    "COMMENT ON COLUMN report_input.input_json IS 'Input JSON: The validated recipe card or bill of materials input in the API''s JSON form, rendered by the worker. It shows a formula''s composition or a configuration''s costs, both business secrets, and a recipe card''s may hold the approver''s name, an employee''s personal data; the class is personal, the stricter of the two, and the input stays a business secret; never logged or returned. Class: personal. Rule: deleted when the report leaves the states queued and generating (BR-09).'",
    "COMMENT ON COLUMN report_input.trace_id IS 'Trace Identifier: W3C trace ID of the request that accepted the report, written on every log entry about its rendering.'",
    "COMMENT ON COLUMN report_input.audit_create_ts IS 'Audit Create Timestamp: When this row was created, set by the database.'",
    "COMMENT ON COLUMN report_input.audit_create_by_consumer_key IS 'Audit Create By Consumer Key: The user who created this row.'",
    "COMMENT ON CONSTRAINT fk_report_report_input ON report_input IS 'Report is rendered from Report Input; Report Input is rendered into Report. Cardinality 1 : 0..1.'",
    "COMMENT ON CONSTRAINT fk_consumer_report_input_audit_create_by ON report_input IS 'Consumer creates Report Input; Report Input is created by Consumer. Cardinality 1 : 0..n.'",
)

DOWNGRADE = (
    "DROP TABLE report_input",
    "DELETE FROM report WHERE report_status_code IN ('queued', 'generating', 'failed')",
    "ALTER TABLE report DROP CONSTRAINT ck_report_error_code",
    "ALTER TABLE report DROP CONSTRAINT ck_report_report_status_code",
    "ALTER TABLE report ADD CONSTRAINT ck_report_report_status_code CHECK "
    "(report_status_code IN ('available', 'expired'))",
    "ALTER TABLE report ALTER COLUMN file_size_cnt SET NOT NULL",
    "ALTER TABLE report ALTER COLUMN expiry_ts SET NOT NULL",
    "ALTER TABLE report ALTER COLUMN generation_ts SET NOT NULL",
    "ALTER TABLE report DROP COLUMN failure_ts",
    "ALTER TABLE report DROP COLUMN error_code",
    "ALTER TABLE report DROP COLUMN acceptance_ts",
)
COMMENTS_DOWN = (
    "COMMENT ON TABLE report IS 'Report: One generated document of one report type, created at a consumer''s request and kept for a limited time.'",
    "COMMENT ON COLUMN report.template_version_num IS 'Template Version Number: Number of the template version the report was rendered with, printed in its footer; versions start at 1.'",
    "COMMENT ON COLUMN report.report_status_code IS 'Report Status Code: Stage of the report in its lifecycle: available until it expires; a report exists only once generated, so there is no pending or failed state. Validation rule: Report Status.'",
    "COMMENT ON COLUMN report.generation_ts IS 'Generation Timestamp: When the report was rendered and became available, printed on it; its retention runs from this moment.'",
    "COMMENT ON COLUMN report.expiry_ts IS 'Expiry Timestamp: When the report''s file is deleted; one year later its record is deleted too. Rule: 7 days after generation_ts, when the report became available (BR-08).'",
    "COMMENT ON COLUMN report.page_cnt IS 'Page Count: Number of pages of a PDF report; null for a CSV report, which has no pages. Rule: null exactly when format_code is csv (BR-07).'",
    "COMMENT ON COLUMN report.file_name IS 'File Name: Name the file is downloaded under, such as KN-07_v3.pdf.'",
    "COMMENT ON COLUMN report.file_size_cnt IS 'File Size Count: Size of the report file in bytes, at most 10 MB, checked before the file is stored.'",
)


def upgrade() -> None:
    for statement in (*UPGRADE, *REPORT_INPUT, *COMMENTS_UP):
        op.execute(statement)


def downgrade() -> None:
    for statement in (*DOWNGRADE, *COMMENTS_DOWN):
        op.execute(statement)
