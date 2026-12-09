"""Polish number and date formats of the reports (SRC-05@v1): a decimal comma, no thousands separator."""

from __future__ import annotations

import datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

PRINTED_ZONE = ZoneInfo("Europe/Warsaw")
"""The time zone of the times printed on a report; the database keeps UTC."""


def decimal_pl(value: Decimal, places: int) -> str:
    """`value` rounded half up to `places` decimals, with a decimal comma: 72.23 -> `72,23`."""
    quantum = Decimal(1).scaleb(-places)
    return f"{value.quantize(quantum, rounding=ROUND_HALF_UP):f}".replace(".", ",")


def quantity_pl(value: Decimal) -> str:
    """`value` without trailing zeros, with a decimal comma: 5.000 -> `5`, 2.50 -> `2,5`."""
    text = f"{value.normalize():f}"
    return text.replace(".", ",")


def date_pl(value: datetime.date) -> str:
    """A date as `dd.mm.yyyy`: 2026-10-14 -> `14.10.2026`."""
    return value.strftime("%d.%m.%Y")


def moment_pl(value: datetime.datetime) -> str:
    """A time in Europe/Warsaw as `yyyy-mm-dd hh:mm`: 2026-11-21T08:14Z -> `2026-11-21 09:14`."""
    return value.astimezone(PRINTED_ZONE).strftime("%Y-%m-%d %H:%M")
