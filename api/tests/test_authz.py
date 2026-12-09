"""The product's per-object rules (app/authz.py): deny by default until a rule allows."""

from __future__ import annotations

import pytest

from app.authz import READ_REPORT, Forbidden, ReportAccess, authorize, ensure
from app.core.auth import Principal


def test_deny_by_default() -> None:
    principal = Principal(subject="someone", roles=frozenset({"Example.Author"}))
    assert not authorize(principal, "read", object())
    with pytest.raises(Forbidden):
        ensure(principal, "read", object())


def test_a_consumer_reads_its_own_report() -> None:
    principal = Principal(subject="formula-maker", roles=frozenset({"Report.Reader"}))
    assert authorize(principal, READ_REPORT, ReportAccess(owner_subject="formula-maker"))


def test_a_consumer_never_reads_another_consumers_report() -> None:
    principal = Principal(subject="blade-maker", roles=frozenset({"Report.Reader"}))
    assert not authorize(principal, READ_REPORT, ReportAccess(owner_subject="formula-maker"))


def test_the_report_rule_covers_only_reading_reports() -> None:
    principal = Principal(subject="formula-maker", roles=frozenset({"Report.Reader"}))
    assert not authorize(principal, "report.delete", ReportAccess(owner_subject="formula-maker"))
    assert not authorize(principal, READ_REPORT, object())
