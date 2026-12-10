"""Request counts shared by every API replica (T-02: NFR-02; ADR-0003).

`request_cnt` holds one row per consumer (token subject) and second of the database clock with the
number of calls, incremented by one statement per `/v1` call. The table is unlogged: a database crash
only resets the counts of the current second, and no write-ahead log is written for rows that live
until the next purge. docs/generated/schema.sql shows a plain table, because the data model convention has
no marker for persistence and `scripts.schema_compare` does not compare it. The change only adds a
table, so the previous release keeps working while the migration runs (expand only, GR-DATA-017).
Comments follow docs/generated/schema.sql.

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = (
    "CREATE UNLOGGED TABLE request_cnt (\n    request_cnt_key bigint GENERATED ALWAYS AS IDENTITY NOT NULL,\n    subject_id varchar(100) NOT NULL,\n    window_ts timestamp with time zone NOT NULL,\n    call_cnt bigint NOT NULL,\n    audit_create_ts timestamp with time zone DEFAULT now() NOT NULL,\n    audit_create_by_consumer_key bigint NOT NULL,\n    CONSTRAINT pk_request_cnt PRIMARY KEY (request_cnt_key),\n    CONSTRAINT ak1_request_cnt UNIQUE (subject_id, window_ts),\n    CONSTRAINT ck_request_cnt_subject_id CHECK (char_length(subject_id) BETWEEN 1 AND 100),\n    CONSTRAINT ck_request_cnt_call_cnt CHECK (call_cnt >= 1)\n)",
    "ALTER TABLE request_cnt ADD CONSTRAINT fk_consumer_request_cnt_audit_create_by FOREIGN KEY (audit_create_by_consumer_key) REFERENCES consumer (consumer_key) ON DELETE RESTRICT",
    "CREATE INDEX if1_request_cnt ON request_cnt (audit_create_by_consumer_key)",
)
COMMENTS = (
    "COMMENT ON TABLE request_cnt IS 'Request Count: The number of calls one consumer made to the API in one second of the database clock, kept until a purge runs more than a minute after that second.'",
    "COMMENT ON COLUMN request_cnt.request_cnt_key IS 'Request Count Key: Surrogate key of the request count.'",
    "COMMENT ON COLUMN request_cnt.subject_id IS 'Subject Identifier: Client ID of the consumer''s application in the identity provider, the subject of the token that made the calls; no reference to the consumer, which a consumer that only reads does not have.'",
    "COMMENT ON COLUMN request_cnt.window_ts IS 'Window Timestamp: Start of the second of the database clock in which the calls were made; every API replica counts in the same second. Rule: a whole second of the database clock; deleted by the first purge more than a minute after it (ADR-0003).'",
    "COMMENT ON COLUMN request_cnt.call_cnt IS 'Call Count: Number of calls the consumer made in the second, refused calls included; one statement per call increments it. Rule: a call over the request limit in its second (RATE_LIMIT_PER_SECOND, 20 by default) is refused with 429 (NFR-02).'",
    "COMMENT ON COLUMN request_cnt.audit_create_ts IS 'Audit Create Timestamp: When this row was created, set by the database.'",
    "COMMENT ON COLUMN request_cnt.audit_create_by_consumer_key IS 'Audit Create By Consumer Key: The user who created this row.'",
    "COMMENT ON CONSTRAINT fk_consumer_request_cnt_audit_create_by ON request_cnt IS 'Consumer creates Request Count; Request Count is created by Consumer. Cardinality 1 : 0..n.'",
)


def upgrade() -> None:
    for statement in (*UPGRADE, *COMMENTS):
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE request_cnt")
