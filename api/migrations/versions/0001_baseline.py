"""Baseline: docs/generated/schema.sql as of this migration (frozen copy, ADR-0039).

Revision ID: 0001
Revises:
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = """\
-- Generated from docs/data-model.md by scripts/data_model_ddl.py. Do not edit: change the model and regenerate.
-- Dialect: PostgreSQL 16. Logical names, definitions, data classes and rules are in COMMENT ON.
-- The erwin export package of this model is docs/generated/data-model/ (scripts/data_model_package.py).

CREATE TABLE consumer (
    consumer_key bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    subject_id varchar(100) NOT NULL,
    audit_create_ts timestamp with time zone DEFAULT now() NOT NULL,
    audit_create_by_consumer_key bigint NOT NULL,
    audit_update_ts timestamp with time zone DEFAULT now() NOT NULL,
    audit_update_by_consumer_key bigint NOT NULL,
    CONSTRAINT pk_consumer PRIMARY KEY (consumer_key),
    CONSTRAINT ak1_consumer UNIQUE (subject_id),
    CONSTRAINT ck_consumer_subject_id CHECK (char_length(subject_id) BETWEEN 1 AND 100)
);
COMMENT ON TABLE consumer IS 'Consumer: A product that requests reports from the service through its API.';
COMMENT ON COLUMN consumer.consumer_key IS 'Consumer Key: Surrogate key of the consumer.';
COMMENT ON COLUMN consumer.subject_id IS 'Subject Identifier: Client ID of the consumer''s application in the identity provider, the subject of its token; recorded on its first request.';
COMMENT ON COLUMN consumer.audit_create_ts IS 'Audit Create Timestamp: When this row was created, set by the database.';
COMMENT ON COLUMN consumer.audit_create_by_consumer_key IS 'Audit Create By Consumer Key: The user who created this row.';
COMMENT ON COLUMN consumer.audit_update_ts IS 'Audit Update Timestamp: When this row was last changed; the application sets it on every update.';
COMMENT ON COLUMN consumer.audit_update_by_consumer_key IS 'Audit Update By Consumer Key: The user who last changed this row.';

CREATE TABLE report (
    report_key bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    report_uid uuid DEFAULT gen_random_uuid() NOT NULL,
    consumer_key bigint NOT NULL,
    report_type_code varchar(20) NOT NULL,
    format_code varchar(20) NOT NULL,
    template_version_num varchar(200) NOT NULL,
    report_status_code varchar(20) NOT NULL,
    generation_ts timestamp with time zone NOT NULL,
    expiry_ts timestamp with time zone NOT NULL,
    page_cnt bigint,
    file_name varchar(200) NOT NULL,
    file_size_cnt bigint NOT NULL,
    audit_create_ts timestamp with time zone DEFAULT now() NOT NULL,
    audit_create_by_consumer_key bigint NOT NULL,
    audit_update_ts timestamp with time zone DEFAULT now() NOT NULL,
    audit_update_by_consumer_key bigint NOT NULL,
    CONSTRAINT pk_report PRIMARY KEY (report_key),
    CONSTRAINT ak1_report UNIQUE (report_uid),
    CONSTRAINT ck_report_report_type_code CHECK (report_type_code IN ('recipe_card', 'bill_of_materials')),
    CONSTRAINT ck_report_format_code CHECK (format_code IN ('pdf', 'csv')),
    CONSTRAINT ck_report_template_version_num CHECK (template_version_num ~ '^[1-9][0-9]*$'),
    CONSTRAINT ck_report_report_status_code CHECK (report_status_code IN ('available', 'expired')),
    CONSTRAINT ck_report_expiry_ts CHECK (expiry_ts > generation_ts),
    CONSTRAINT ck_report_page_cnt CHECK (page_cnt >= 1),
    CONSTRAINT ck_report_file_name CHECK (char_length(file_name) BETWEEN 1 AND 200),
    CONSTRAINT ck_report_file_size_cnt CHECK (file_size_cnt BETWEEN 1 AND 10485760)
);
COMMENT ON TABLE report IS 'Report: One generated document of one report type, created at a consumer''s request and kept for a limited time.';
COMMENT ON COLUMN report.report_key IS 'Report Key: Surrogate key of the report.';
COMMENT ON COLUMN report.report_uid IS 'Report UID: Identifier of the report in the API.';
COMMENT ON COLUMN report.consumer_key IS 'Consumer Key: The consumer that requested the report and alone may read it. Rule: only this consumer reads the report (BR-04).';
COMMENT ON COLUMN report.report_type_code IS 'Report Type Code: Kind of report, which fixes its template, its format, the role that creates it and the consistency check of its input. Validation rule: Report Type.';
COMMENT ON COLUMN report.format_code IS 'Format Code: Format of the report''s file, the one format of its report type. Validation rule: Report Format. Rule: pdf for recipe_card and csv for bill_of_materials (BR-07).';
COMMENT ON COLUMN report.template_version_num IS 'Template Version Number: Number of the template version the report was rendered with, printed in its footer; versions start at 1.';
COMMENT ON COLUMN report.report_status_code IS 'Report Status Code: Stage of the report in its lifecycle: available until it expires; a report exists only once generated, so there is no pending or failed state. Validation rule: Report Status.';
COMMENT ON COLUMN report.generation_ts IS 'Generation Timestamp: When the report was generated, printed on it.';
COMMENT ON COLUMN report.expiry_ts IS 'Expiry Timestamp: When the report''s file is deleted; one year later its record is deleted too. Rule: 30 days after generation_ts (BR-08).';
COMMENT ON COLUMN report.page_cnt IS 'Page Count: Number of pages of a PDF report; null for a CSV report, which has no pages. Rule: null exactly when format_code is csv (BR-07).';
COMMENT ON COLUMN report.file_name IS 'File Name: Name the file is downloaded under, such as KN-07_v3.pdf.';
COMMENT ON COLUMN report.file_size_cnt IS 'File Size Count: Size of the report file in bytes, at most 10 MB, checked before the file is stored.';
COMMENT ON COLUMN report.audit_create_ts IS 'Audit Create Timestamp: When this row was created, set by the database.';
COMMENT ON COLUMN report.audit_create_by_consumer_key IS 'Audit Create By Consumer Key: The user who created this row.';
COMMENT ON COLUMN report.audit_update_ts IS 'Audit Update Timestamp: When this row was last changed; the application sets it on every update.';
COMMENT ON COLUMN report.audit_update_by_consumer_key IS 'Audit Update By Consumer Key: The user who last changed this row.';

CREATE TABLE report_file (
    report_key bigint NOT NULL,
    file_bin bytea NOT NULL,
    audit_create_ts timestamp with time zone DEFAULT now() NOT NULL,
    audit_create_by_consumer_key bigint NOT NULL,
    CONSTRAINT pk_report_file PRIMARY KEY (report_key)
);
COMMENT ON TABLE report_file IS 'Report File: The rendered PDF or CSV file of a report, kept until the report expires.';
COMMENT ON COLUMN report_file.report_key IS 'Report Key: The report this file belongs to.';
COMMENT ON COLUMN report_file.file_bin IS 'File Binary: Bytes of the rendered PDF or CSV file; it shows a formula''s composition or a configuration''s costs, both business secrets, and is the only copy of them the service keeps. Class: confidential. Rule: deleted when the report expires (BR-08).';
COMMENT ON COLUMN report_file.audit_create_ts IS 'Audit Create Timestamp: When this row was created, set by the database.';
COMMENT ON COLUMN report_file.audit_create_by_consumer_key IS 'Audit Create By Consumer Key: The user who created this row.';

ALTER TABLE report ADD CONSTRAINT fk_consumer_report FOREIGN KEY (consumer_key) REFERENCES consumer (consumer_key) ON DELETE RESTRICT;
COMMENT ON CONSTRAINT fk_consumer_report ON report IS 'Consumer requests Report; Report is requested by Consumer. Cardinality 1 : 0..n.';
ALTER TABLE report_file ADD CONSTRAINT fk_report_report_file FOREIGN KEY (report_key) REFERENCES report (report_key) ON DELETE CASCADE;
COMMENT ON CONSTRAINT fk_report_report_file ON report_file IS 'Report is stored as Report File; Report File stores Report. Cardinality 1 : 0..1.';
ALTER TABLE consumer ADD CONSTRAINT fk_consumer_consumer_audit_create_by FOREIGN KEY (audit_create_by_consumer_key) REFERENCES consumer (consumer_key) ON DELETE RESTRICT;
COMMENT ON CONSTRAINT fk_consumer_consumer_audit_create_by ON consumer IS 'Consumer creates Consumer; Consumer is created by Consumer. Cardinality 1 : 0..n.';
ALTER TABLE consumer ADD CONSTRAINT fk_consumer_consumer_audit_update_by FOREIGN KEY (audit_update_by_consumer_key) REFERENCES consumer (consumer_key) ON DELETE RESTRICT;
COMMENT ON CONSTRAINT fk_consumer_consumer_audit_update_by ON consumer IS 'Consumer last updates Consumer; Consumer is last updated by Consumer. Cardinality 1 : 0..n.';
ALTER TABLE report ADD CONSTRAINT fk_consumer_report_audit_create_by FOREIGN KEY (audit_create_by_consumer_key) REFERENCES consumer (consumer_key) ON DELETE RESTRICT;
COMMENT ON CONSTRAINT fk_consumer_report_audit_create_by ON report IS 'Consumer creates Report; Report is created by Consumer. Cardinality 1 : 0..n.';
ALTER TABLE report ADD CONSTRAINT fk_consumer_report_audit_update_by FOREIGN KEY (audit_update_by_consumer_key) REFERENCES consumer (consumer_key) ON DELETE RESTRICT;
COMMENT ON CONSTRAINT fk_consumer_report_audit_update_by ON report IS 'Consumer last updates Report; Report is last updated by Consumer. Cardinality 1 : 0..n.';
ALTER TABLE report_file ADD CONSTRAINT fk_consumer_report_file_audit_create_by FOREIGN KEY (audit_create_by_consumer_key) REFERENCES consumer (consumer_key) ON DELETE RESTRICT;
COMMENT ON CONSTRAINT fk_consumer_report_file_audit_create_by ON report_file IS 'Consumer creates Report File; Report File is created by Consumer. Cardinality 1 : 0..n.';

CREATE INDEX if1_consumer ON consumer (audit_create_by_consumer_key);
CREATE INDEX if2_consumer ON consumer (audit_update_by_consumer_key);
CREATE INDEX if1_report ON report (consumer_key);
CREATE INDEX if2_report ON report (audit_create_by_consumer_key);
CREATE INDEX if3_report ON report (audit_update_by_consumer_key);
CREATE INDEX if1_report_file ON report_file (report_key);
CREATE INDEX if2_report_file ON report_file (audit_create_by_consumer_key);
"""

# The system user (core US-32): app.core.audit attributes jobs and new users to it.
SEED = """\
INSERT INTO consumer (consumer_key, subject_id, audit_create_by_consumer_key, audit_update_by_consumer_key) OVERRIDING SYSTEM VALUE VALUES (1, 'system', 1, 1);
SELECT setval(pg_get_serial_sequence('consumer', 'consumer_key'), 1);
"""


def upgrade() -> None:
    op.execute(SCHEMA)
    op.execute(SEED)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS report_file CASCADE")
    op.execute("DROP TABLE IF EXISTS report CASCADE")
    op.execute("DROP TABLE IF EXISTS consumer CASCADE")
