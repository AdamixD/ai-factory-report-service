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
    acceptance_ts timestamp with time zone NOT NULL,
    report_status_code varchar(20) NOT NULL,
    generation_ts timestamp with time zone,
    expiry_ts timestamp with time zone,
    page_cnt bigint,
    file_name varchar(200) NOT NULL,
    file_size_cnt bigint,
    error_code varchar(20),
    failure_ts timestamp with time zone,
    audit_create_ts timestamp with time zone DEFAULT now() NOT NULL,
    audit_create_by_consumer_key bigint NOT NULL,
    audit_update_ts timestamp with time zone DEFAULT now() NOT NULL,
    audit_update_by_consumer_key bigint NOT NULL,
    CONSTRAINT pk_report PRIMARY KEY (report_key),
    CONSTRAINT ak1_report UNIQUE (report_uid),
    CONSTRAINT ck_report_report_type_code CHECK (report_type_code IN ('recipe_card', 'bill_of_materials')),
    CONSTRAINT ck_report_format_code CHECK (format_code IN ('pdf', 'csv')),
    CONSTRAINT ck_report_template_version_num CHECK (template_version_num ~ '^[1-9][0-9]*$'),
    CONSTRAINT ck_report_report_status_code CHECK (report_status_code IN ('queued', 'generating', 'available', 'failed', 'expired')),
    CONSTRAINT ck_report_expiry_ts CHECK (expiry_ts > generation_ts),
    CONSTRAINT ck_report_page_cnt CHECK (page_cnt >= 1),
    CONSTRAINT ck_report_file_name CHECK (char_length(file_name) BETWEEN 1 AND 200),
    CONSTRAINT ck_report_file_size_cnt CHECK (file_size_cnt BETWEEN 1 AND 10485760),
    CONSTRAINT ck_report_error_code CHECK (error_code IN ('generation_timeout', 'file_too_large', 'generation_failed'))
);
COMMENT ON TABLE report IS 'Report: One document of one report type, accepted at a consumer''s request, rendered asynchronously and kept for a limited time.';
COMMENT ON COLUMN report.report_key IS 'Report Key: Surrogate key of the report.';
COMMENT ON COLUMN report.report_uid IS 'Report UID: Identifier of the report in the API.';
COMMENT ON COLUMN report.consumer_key IS 'Consumer Key: The consumer that requested the report and alone may read it. Rule: only this consumer reads the report (BR-04).';
COMMENT ON COLUMN report.report_type_code IS 'Report Type Code: Kind of report, which fixes its template, its format, the role that creates it and the consistency check of its input. Validation rule: Report Type.';
COMMENT ON COLUMN report.format_code IS 'Format Code: Format of the report''s file, the one format of its report type. Validation rule: Report Format. Rule: pdf for recipe_card and csv for bill_of_materials (BR-07).';
COMMENT ON COLUMN report.template_version_num IS 'Template Version Number: Number of the template version current when the report was accepted, which renders it and is printed in its footer; versions start at 1.';
COMMENT ON COLUMN report.acceptance_ts IS 'Acceptance Timestamp: When the service accepted the report''s valid input and answered 202; the report''s generation time bound of 120 seconds runs from it.';
COMMENT ON COLUMN report.report_status_code IS 'Report Status Code: Stage of the report in its lifecycle as last recorded: queued from its acceptance, generating while a worker renders it, then available or failed; an available report becomes expired when its file is deleted. A read computes the current stage from the times, so a queued or generating report past its time bound reads failed and an available one past its expiry reads expired. Validation rule: Report Status.';
COMMENT ON COLUMN report.generation_ts IS 'Generation Timestamp: When rendering of the report started, the time printed on it; the report became available a few seconds later, when its file was stored; null while the report is queued or generating and for a failed report. Rule: null exactly until the report is rendered (BR-07).';
COMMENT ON COLUMN report.expiry_ts IS 'Expiry Timestamp: When the report''s file is deleted, 7 days after the report became available; one year later its record is deleted too; null until the report is rendered. Rule: 7 days after the report became available, when its file was stored a few seconds after generation_ts, and null exactly when generation_ts is null (BR-08).';
COMMENT ON COLUMN report.page_cnt IS 'Page Count: Number of pages of a rendered PDF report; null for a CSV report, which has no pages, and until the report is rendered. Rule: null exactly when format_code is csv or the report is not rendered (BR-07).';
COMMENT ON COLUMN report.file_name IS 'File Name: Name the file is downloaded under, such as KN-07_v3.pdf, derived from the input at acceptance.';
COMMENT ON COLUMN report.file_size_cnt IS 'File Size Count: Size of the report file in bytes, at most 10 MB, checked before the file is stored; null until the report is rendered and for a failed report. Rule: null exactly until the report is rendered (BR-07).';
COMMENT ON COLUMN report.error_code IS 'Error Code: Why the report failed; null unless the report is failed. Validation rule: Report Error. Rule: not null exactly when the report is failed (FR-25).';
COMMENT ON COLUMN report.failure_ts IS 'Failure Timestamp: When the report failed: when its rendering ended in an error, or its acceptance time plus the time bound for a timeout; null unless the report is failed; not shown in the API. Rule: not null exactly when the report is failed; its record is deleted one year later (BR-08).';
COMMENT ON COLUMN report.audit_create_ts IS 'Audit Create Timestamp: When this row was created, set by the database.';
COMMENT ON COLUMN report.audit_create_by_consumer_key IS 'Audit Create By Consumer Key: The user who created this row.';
COMMENT ON COLUMN report.audit_update_ts IS 'Audit Update Timestamp: When this row was last changed; the application sets it on every update.';
COMMENT ON COLUMN report.audit_update_by_consumer_key IS 'Audit Update By Consumer Key: The user who last changed this row.';

CREATE TABLE report_file (
    report_key bigint NOT NULL,
    blob_name varchar(200) NOT NULL,
    audit_create_ts timestamp with time zone DEFAULT now() NOT NULL,
    audit_create_by_consumer_key bigint NOT NULL,
    CONSTRAINT pk_report_file PRIMARY KEY (report_key),
    CONSTRAINT ak1_report_file UNIQUE (blob_name),
    CONSTRAINT ck_report_file_blob_name CHECK (char_length(blob_name) BETWEEN 1 AND 100)
);
COMMENT ON TABLE report_file IS 'Report File: The rendered PDF or CSV file of a report, kept until the report expires.';
COMMENT ON COLUMN report_file.report_key IS 'Report Key: The report this file belongs to.';
COMMENT ON COLUMN report_file.blob_name IS 'Blob Name: Name of the blob in the report files container that holds the file''s bytes, such as <report_uid>.pdf; the name carries no business data, its class is the class of the blob it names. The blob holds a formula''s composition or a configuration''s costs, both business secrets, and is the only copy of them the service keeps; a recipe card also prints the approver''s name when the consumer sends it, so the blob may hold an employee''s personal data for the report''s 7 days; the class is personal, the stricter of the two, and the blob stays a business secret. Class: personal. Rule: the report''s report_uid (36 characters) and its format_code as extension, so 40 characters, within the limit; deleted with its blob when the report expires (BR-08).';
COMMENT ON COLUMN report_file.audit_create_ts IS 'Audit Create Timestamp: When this row was created, set by the database.';
COMMENT ON COLUMN report_file.audit_create_by_consumer_key IS 'Audit Create By Consumer Key: The user who created this row.';

CREATE TABLE report_input (
    report_key bigint NOT NULL,
    input_json jsonb NOT NULL,
    trace_id varchar(100) NOT NULL,
    audit_create_ts timestamp with time zone DEFAULT now() NOT NULL,
    audit_create_by_consumer_key bigint NOT NULL,
    CONSTRAINT pk_report_input PRIMARY KEY (report_key),
    CONSTRAINT ck_report_input_trace_id CHECK (trace_id ~ '^[0-9a-f]{32}$')
);
COMMENT ON TABLE report_input IS 'Report Input: The input a consumer sent to create one report, kept only while the report is queued or generating, with the trace ID of the request that accepted it.';
COMMENT ON COLUMN report_input.report_key IS 'Report Key: The report rendered from this input.';
COMMENT ON COLUMN report_input.input_json IS 'Input JSON: The validated recipe card or bill of materials input in the API''s JSON form, rendered by the worker. It shows a formula''s composition or a configuration''s costs, both business secrets, and a recipe card''s may hold the approver''s name, an employee''s personal data; the class is personal, the stricter of the two, and the input stays a business secret; never logged or returned. Class: personal. Rule: deleted when the report leaves the states queued and generating (BR-09).';
COMMENT ON COLUMN report_input.trace_id IS 'Trace Identifier: W3C trace ID of the request that accepted the report, written on every log entry about its rendering.';
COMMENT ON COLUMN report_input.audit_create_ts IS 'Audit Create Timestamp: When this row was created, set by the database.';
COMMENT ON COLUMN report_input.audit_create_by_consumer_key IS 'Audit Create By Consumer Key: The user who created this row.';

CREATE TABLE request_cnt (
    request_cnt_key bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
    subject_id varchar(100) NOT NULL,
    window_ts timestamp with time zone NOT NULL,
    call_cnt bigint NOT NULL,
    audit_create_ts timestamp with time zone DEFAULT now() NOT NULL,
    audit_create_by_consumer_key bigint NOT NULL,
    CONSTRAINT pk_request_cnt PRIMARY KEY (request_cnt_key),
    CONSTRAINT ak1_request_cnt UNIQUE (subject_id, window_ts),
    CONSTRAINT ck_request_cnt_subject_id CHECK (char_length(subject_id) BETWEEN 1 AND 100),
    CONSTRAINT ck_request_cnt_call_cnt CHECK (call_cnt >= 1)
);
COMMENT ON TABLE request_cnt IS 'Request Count: The number of calls one consumer made to the API in one second of the database clock, kept until a purge runs more than a minute after that second.';
COMMENT ON COLUMN request_cnt.request_cnt_key IS 'Request Count Key: Surrogate key of the request count.';
COMMENT ON COLUMN request_cnt.subject_id IS 'Subject Identifier: Client ID of the consumer''s application in the identity provider, the subject of the token that made the calls; no reference to the consumer, which a consumer that only reads does not have.';
COMMENT ON COLUMN request_cnt.window_ts IS 'Window Timestamp: Start of the second of the database clock in which the calls were made; every API replica counts in the same second. Rule: a whole second of the database clock; deleted by the first purge more than a minute after it (ADR-0003).';
COMMENT ON COLUMN request_cnt.call_cnt IS 'Call Count: Number of calls the consumer made in the second, refused calls included; one statement per call increments it. Rule: a call over the request limit in its second (RATE_LIMIT_PER_SECOND, 20 by default) is refused with 429 (NFR-02).';
COMMENT ON COLUMN request_cnt.audit_create_ts IS 'Audit Create Timestamp: When this row was created, set by the database.';
COMMENT ON COLUMN request_cnt.audit_create_by_consumer_key IS 'Audit Create By Consumer Key: The user who created this row.';

ALTER TABLE report ADD CONSTRAINT fk_consumer_report FOREIGN KEY (consumer_key) REFERENCES consumer (consumer_key) ON DELETE RESTRICT;
COMMENT ON CONSTRAINT fk_consumer_report ON report IS 'Consumer requests Report; Report is requested by Consumer. Cardinality 1 : 0..n.';
ALTER TABLE report_file ADD CONSTRAINT fk_report_report_file FOREIGN KEY (report_key) REFERENCES report (report_key) ON DELETE CASCADE;
COMMENT ON CONSTRAINT fk_report_report_file ON report_file IS 'Report is stored as Report File; Report File stores Report. Cardinality 1 : 0..1.';
ALTER TABLE report_input ADD CONSTRAINT fk_report_report_input FOREIGN KEY (report_key) REFERENCES report (report_key) ON DELETE CASCADE;
COMMENT ON CONSTRAINT fk_report_report_input ON report_input IS 'Report is rendered from Report Input; Report Input is rendered into Report. Cardinality 1 : 0..1.';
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
ALTER TABLE report_input ADD CONSTRAINT fk_consumer_report_input_audit_create_by FOREIGN KEY (audit_create_by_consumer_key) REFERENCES consumer (consumer_key) ON DELETE RESTRICT;
COMMENT ON CONSTRAINT fk_consumer_report_input_audit_create_by ON report_input IS 'Consumer creates Report Input; Report Input is created by Consumer. Cardinality 1 : 0..n.';
ALTER TABLE request_cnt ADD CONSTRAINT fk_consumer_request_cnt_audit_create_by FOREIGN KEY (audit_create_by_consumer_key) REFERENCES consumer (consumer_key) ON DELETE RESTRICT;
COMMENT ON CONSTRAINT fk_consumer_request_cnt_audit_create_by ON request_cnt IS 'Consumer creates Request Count; Request Count is created by Consumer. Cardinality 1 : 0..n.';

CREATE INDEX if1_consumer ON consumer (audit_create_by_consumer_key);
CREATE INDEX if2_consumer ON consumer (audit_update_by_consumer_key);
CREATE INDEX if1_report ON report (consumer_key);
CREATE INDEX if2_report ON report (audit_create_by_consumer_key);
CREATE INDEX if3_report ON report (audit_update_by_consumer_key);
CREATE INDEX if1_report_file ON report_file (report_key);
CREATE INDEX if2_report_file ON report_file (audit_create_by_consumer_key);
CREATE INDEX if1_report_input ON report_input (report_key);
CREATE INDEX if2_report_input ON report_input (audit_create_by_consumer_key);
CREATE INDEX if1_request_cnt ON request_cnt (audit_create_by_consumer_key);
