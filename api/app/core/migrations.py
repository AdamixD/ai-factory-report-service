"""Helpers for migrations after production (ADR-0039).

A narrowing change (shorter length, lower precision, smaller range, `text` to `enum`)
starts with `require_fits`: the migration stops when rows would not fit, unless it names
the conversion for them. The expand/contract recipe is in `docs/structure.md`.
"""

from __future__ import annotations

from sqlalchemy import Connection, text


class NarrowingBlocked(Exception):
    pass


def require_fits(connection: Connection, count_sql: str, *, conversion: str | None = None) -> int:
    """Run `count_sql` (counting rows that would not fit); stop on a non-zero count.

    With `conversion` (the plan's named conversion for those rows) the count is returned
    and the migration continues.
    """
    count = int(connection.execute(text(count_sql)).scalar_one())
    if count and conversion is None:
        raise NarrowingBlocked(
            f"{count} row(s) would not fit; name their conversion in the migration (ADR-0039)"
        )
    return count
