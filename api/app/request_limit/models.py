"""Typed model of `request_cnt` of docs/generated/schema.sql (docs/data-model.md, ADR-0003).

Migration 0005 creates the table unlogged; the model, like schema.sql, cannot say so. Comments come
from the data model through the migration; the model does not repeat them.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class RequestCount(Base):
    """The number of calls one consumer made to the API in one second of the database clock."""

    __tablename__ = "request_cnt"
    __table_args__ = (
        UniqueConstraint("subject_id", "window_ts", name="ak1_request_cnt"),
        CheckConstraint("char_length(subject_id) BETWEEN 1 AND 100", name="ck_request_cnt_subject_id"),
        CheckConstraint("call_cnt >= 1", name="ck_request_cnt_call_cnt"),
        Index("if1_request_cnt", "audit_create_by_consumer_key"),
    )

    request_cnt_key: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    subject_id: Mapped[str] = mapped_column(String(100))
    window_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    call_cnt: Mapped[int] = mapped_column(BigInteger)
    audit_create_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    audit_create_by_consumer_key: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "consumer.consumer_key", name="fk_consumer_request_cnt_audit_create_by", ondelete="RESTRICT"
        ),
    )
