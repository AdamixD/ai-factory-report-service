"""Queries of the report tables: the only module of the domain that touches the database."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.reports.models import Report


def add_report(session: Session, report: Report) -> Report:
    """Insert `report` with its file (one row each); the caller's transaction commits them."""
    session.add(report)
    session.flush()
    return report
