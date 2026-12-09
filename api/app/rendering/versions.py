"""Template versions of every report type (FR-16, ADR-0001).

A report type's templates live in `app/templates/<report type>/v<n>/`, whatever the format:
HTML and CSS for a PDF (`pdf.py`), the labels of a CSV (`csv_report.py`). The current version is
the highest `v<n>`; a report records the version it was rendered with, so a later version never
changes an existing report, and a released version is never edited.
"""

from __future__ import annotations

import re
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
VERSION_DIRECTORY = re.compile(r"v([1-9][0-9]*)")


class TemplateNotFound(LookupError):
    """A report type without a template version."""


def current_version(report_type: str) -> int:
    """The highest template version of `report_type` (`app/templates/<report_type>/v<n>/`)."""
    directory = TEMPLATES / report_type
    versions = [
        int(match.group(1))
        for entry in (directory.iterdir() if directory.is_dir() else ())
        if entry.is_dir() and (match := VERSION_DIRECTORY.fullmatch(entry.name))
    ]
    if not versions:
        raise TemplateNotFound(f"no template version of {report_type}")
    return max(versions)
