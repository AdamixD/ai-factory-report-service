"""Migration 0004 makes reports asynchronous on PostgreSQL (US-06: plan decision 2; spec Assumptions).

A report stored before it was accepted and rendered in one request: the upgrade sets its acceptance
time to its generation time and changes nothing else. The downgrade deletes the reports 0.4.x cannot
represent (queued, generating, failed) with their inputs and keeps the others as they were.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest

from tests.migration_rows import Database, consumer, database_at, rendered_report, report_row

pytestmark = pytest.mark.db

SEVEN_DAYS = timedelta(days=7)
UNCHANGED = (
    "report_status_code",
    "generation_ts",
    "expiry_ts",
    "page_cnt",
    "file_size_cnt",
    "audit_update_ts",
    "audit_update_by_consumer_key",
    "has_file",
)


@pytest.fixture
def database() -> Iterator[Database]:
    """A throwaway database at revision 0003, before asynchronous generation."""
    yield from database_at("0003")


def test_the_upgrade_sets_the_acceptance_time_to_the_generation_time_and_changes_nothing_else(
    database: Database,
) -> None:
    owner = consumer(database, "formula-maker")
    now = datetime.now(UTC)
    available = rendered_report(database, owner, now - timedelta(days=1), SEVEN_DAYS)
    expired = rendered_report(
        database, owner, now - timedelta(days=9), SEVEN_DAYS, status="expired", file=False
    )
    before = {uid: report_row(database, uid) for uid in (available, expired)}

    database.migrate("0004")

    for uid, old in before.items():
        new = report_row(database, uid)
        assert old is not None
        assert new is not None
        assert new["acceptance_ts"] == old["generation_ts"]
        assert (new["error_code"], new["failure_ts"]) == (None, None)
        assert {column: new[column] for column in UNCHANGED} == {column: old[column] for column in UNCHANGED}


def test_the_downgrade_deletes_only_the_reports_0_4_cannot_represent(database: Database) -> None:
    owner = consumer(database, "formula-maker")
    available = rendered_report(database, owner, datetime.now(UTC), SEVEN_DAYS)
    database.migrate("0004")
    pending = database.execute(
        "INSERT INTO report (consumer_key, report_type_code, format_code, template_version_num, acceptance_ts, "
        "report_status_code, file_name, audit_create_by_consumer_key, audit_update_by_consumer_key) VALUES "
        "(:owner, 'recipe_card', 'pdf', '2', now(), 'queued', 'KN-07_v3.pdf', :owner, :owner) RETURNING report_key",
        owner=owner,
    )[0][0]
    database.execute(
        "INSERT INTO report_input (report_key, input_json, trace_id, audit_create_by_consumer_key) "
        "VALUES (:key, '{}', :trace, :owner)",
        key=pending,
        owner=owner,
        trace="0" * 31 + "1",
    )
    database.execute(
        "INSERT INTO report (consumer_key, report_type_code, format_code, template_version_num, acceptance_ts, "
        "report_status_code, file_name, error_code, failure_ts, audit_create_by_consumer_key, "
        "audit_update_by_consumer_key) VALUES (:owner, 'recipe_card', 'pdf', '2', now(), 'failed', "
        "'KN-07_v3.pdf', 'generation_failed', now(), :owner, :owner)",
        owner=owner,
    )

    database.migrate("0003", down=True)

    assert database.execute("SELECT count(*) FROM report")[0][0] == 1
    row = report_row(database, available)
    assert row is not None
    assert (row["report_status_code"], row["has_file"]) == ("available", True)
    assert "acceptance_ts" not in row
