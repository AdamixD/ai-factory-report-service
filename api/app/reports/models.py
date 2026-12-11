"""Typed models of the tables of docs/generated/schema.sql (docs/data-model.md, ADR-0068).

Comments come from the data model through the baseline migration; the models do not repeat them.
`app.core.audit` fills the audit user columns from the caller; the timestamps default to now().
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

CONSUMER_KEY = "consumer.consumer_key"


class Consumer(Base):
    """A product that requests reports through the API; the user table of the audit columns."""

    __tablename__ = "consumer"
    __table_args__ = (
        UniqueConstraint("subject_id", name="ak1_consumer"),
        CheckConstraint("char_length(subject_id) BETWEEN 1 AND 100", name="ck_consumer_subject_id"),
        Index("if1_consumer", "audit_create_by_consumer_key"),
        Index("if2_consumer", "audit_update_by_consumer_key"),
    )

    consumer_key: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    subject_id: Mapped[str] = mapped_column(String(100))
    audit_create_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    audit_create_by_consumer_key: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(CONSUMER_KEY, name="fk_consumer_consumer_audit_create_by", ondelete="RESTRICT"),
    )
    audit_update_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    audit_update_by_consumer_key: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(CONSUMER_KEY, name="fk_consumer_consumer_audit_update_by", ondelete="RESTRICT"),
    )


class Report(Base):
    """One document of one report type, accepted, rendered asynchronously and kept for a limited time."""

    __tablename__ = "report"
    __table_args__ = (
        UniqueConstraint("report_uid", name="ak1_report"),
        CheckConstraint(
            "report_type_code IN ('recipe_card', 'bill_of_materials')", name="ck_report_report_type_code"
        ),
        CheckConstraint("format_code IN ('pdf', 'csv')", name="ck_report_format_code"),
        CheckConstraint("template_version_num ~ '^[1-9][0-9]*$'", name="ck_report_template_version_num"),
        CheckConstraint(
            "report_status_code IN ('queued', 'generating', 'available', 'failed', 'expired')",
            name="ck_report_report_status_code",
        ),
        CheckConstraint("expiry_ts > generation_ts", name="ck_report_expiry_ts"),
        CheckConstraint("page_cnt >= 1", name="ck_report_page_cnt"),
        CheckConstraint("char_length(file_name) BETWEEN 1 AND 200", name="ck_report_file_name"),
        CheckConstraint("file_size_cnt BETWEEN 1 AND 10485760", name="ck_report_file_size_cnt"),
        CheckConstraint(
            "error_code IN ('generation_timeout', 'file_too_large', 'generation_failed')",
            name="ck_report_error_code",
        ),
        Index("if1_report", "consumer_key"),
        Index("if2_report", "audit_create_by_consumer_key"),
        Index("if3_report", "audit_update_by_consumer_key"),
    )

    report_key: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    report_uid: Mapped[uuid.UUID] = mapped_column(Uuid, server_default=func.gen_random_uuid())
    consumer_key: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(CONSUMER_KEY, name="fk_consumer_report", ondelete="RESTRICT")
    )
    report_type_code: Mapped[str] = mapped_column(String(20))
    format_code: Mapped[str] = mapped_column(String(20))
    template_version_num: Mapped[str] = mapped_column(String(200))
    acceptance_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    report_status_code: Mapped[str] = mapped_column(String(20))
    generation_ts: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expiry_ts: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    page_cnt: Mapped[int | None] = mapped_column(BigInteger)
    file_name: Mapped[str] = mapped_column(String(200))
    file_size_cnt: Mapped[int | None] = mapped_column(BigInteger)
    error_code: Mapped[str | None] = mapped_column(String(20))
    failure_ts: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    audit_create_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    audit_create_by_consumer_key: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(CONSUMER_KEY, name="fk_consumer_report_audit_create_by", ondelete="RESTRICT")
    )
    audit_update_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    audit_update_by_consumer_key: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(CONSUMER_KEY, name="fk_consumer_report_audit_update_by", ondelete="RESTRICT")
    )

    file: Mapped[ReportFile | None] = relationship(back_populates="report", cascade="all, delete-orphan")
    input: Mapped[ReportInput | None] = relationship(back_populates="report", cascade="all, delete-orphan")


class ReportFile(Base):
    """The rendered PDF or CSV file of a report, kept until the report expires; its bytes are the blob
    `blob_name` in Azure Blob Storage (`app.core.blob`)."""

    __tablename__ = "report_file"
    __table_args__ = (
        UniqueConstraint("blob_name", name="ak1_report_file"),
        CheckConstraint("char_length(blob_name) BETWEEN 1 AND 100", name="ck_report_file_blob_name"),
        Index("if1_report_file", "report_key"),
        Index("if2_report_file", "audit_create_by_consumer_key"),
    )

    report_key: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("report.report_key", name="fk_report_report_file", ondelete="CASCADE"),
        primary_key=True,
    )
    blob_name: Mapped[str] = mapped_column(String(200))
    audit_create_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    audit_create_by_consumer_key: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(CONSUMER_KEY, name="fk_consumer_report_file_audit_create_by", ondelete="RESTRICT"),
    )

    report: Mapped[Report] = relationship(back_populates="file")


class ReportInput(Base):
    """A report's input (a business secret, may hold personal data), kept while it is queued or generating."""

    __tablename__ = "report_input"
    __table_args__ = (
        CheckConstraint("trace_id ~ '^[0-9a-f]{32}$'", name="ck_report_input_trace_id"),
        Index("if1_report_input", "report_key"),
        Index("if2_report_input", "audit_create_by_consumer_key"),
    )

    report_key: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("report.report_key", name="fk_report_report_input", ondelete="CASCADE"),
        primary_key=True,
    )
    input_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    trace_id: Mapped[str] = mapped_column(String(100))
    audit_create_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    audit_create_by_consumer_key: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(CONSUMER_KEY, name="fk_consumer_report_input_audit_create_by", ondelete="RESTRICT"),
    )

    report: Mapped[Report] = relationship(back_populates="input")
