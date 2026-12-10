"""CSV writing for reports, by the standard library (ADR-0001), in the byte format of SRC-06@v1.

A file is UTF-8 without a byte order mark, with ";" between cells, LF line endings and a final
newline, every row padded to the template's column count (PO 2026-12-09). A cell that holds ";",
a double quote, a CR or an LF is enclosed in double quotes with each inner double quote doubled,
and no other cell is quoted (RFC 4180). A text cell of a consumer that would open as a formula in
a spreadsheet is prefixed with an apostrophe (`text`). A template version is a file
`app/templates/<report type>/v<n>/<document>.toml` of labels (FR-16): this module knows no report
type; the service of each type builds its rows from its template.
"""

from __future__ import annotations

import csv
import io
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.rendering.versions import TEMPLATES, current_version

FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")
"""What a spreadsheet may read as the start of a formula (OWASP, CSV injection; PO 2026-12-09)."""


@dataclass(frozen=True)
class CsvTemplate:
    """The labels of one template version and its number."""

    version: int
    labels: dict[str, Any]


def load(report_type: str, document: str, version: int | None = None) -> CsvTemplate:
    """`version` (default: the current one) of `<document>.toml` of `report_type`."""
    version = version or current_version(report_type)
    path = TEMPLATES / report_type / f"v{version}" / f"{document}.toml"
    with path.open("rb") as file:
        return CsvTemplate(version=version, labels=tomllib.load(file))


def text(value: str) -> str:
    """A consumer's text as a cell: prefixed with an apostrophe when it starts like a formula."""
    return f"'{value}" if value.startswith(FORMULA_STARTS) else value


def write(rows: Sequence[Sequence[str]], columns: int) -> bytes:
    """`rows` as the bytes of a CSV file, each row padded with empty cells to `columns`."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=";", quotechar='"', lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    for row in rows:
        if len(row) > columns:
            raise ValueError(f"a row has {len(row)} cells; the template has {columns} columns")
        writer.writerow([*row, *([""] * (columns - len(row)))])
    return buffer.getvalue().encode("utf-8")
