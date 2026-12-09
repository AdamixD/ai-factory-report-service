"""Creating a bill of materials: write the input as the CSV of the current template, store the report.

The rows follow FR-06 and SRC-06@v1: the header with the input's currency, one row per line in
input order, the total row, then the configuration, the generation date and the template version.
Amounts have two decimals and a decimal comma, quantities are integers (FR-07); the consumer's
texts are written as sent, prefixed against formulas (`csv_report.text`), never interpreted. The
input itself is never stored or logged (BR-09, NFR-05).
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime

from app.bills_of_materials.schemas import BillOfMaterialsInput
from app.core.audit import AuditedSession
from app.rendering import csv_report
from app.rendering.csv_report import CsvTemplate
from app.rendering.formats import day_iso, decimal_pl
from app.reports.creation import create_report
from app.reports.models import Report

REPORT_TYPE = "bill_of_materials"
FORMAT = "csv"
DOCUMENT = "bom"
AMOUNT_PLACES = 2
"""FR-07: prices and values with two decimals."""

UNSAFE_FILE_CHARACTERS = re.compile(r"[^A-Za-z0-9._-]")


def file_name(configuration_id: str) -> str:
    """`<configurationId>.csv` (`cfg-0042.csv`); other characters become `_` (PO 2026-12-09)."""
    return UNSAFE_FILE_CHARACTERS.sub("_", configuration_id) + ".csv"


def rows(bom: BillOfMaterialsInput, template: CsvTemplate, generated_at: datetime) -> list[list[str]]:
    """The cells of the file, row by row, in the order of FR-06."""
    labels = template.labels
    types: dict[str, str] = labels["component_types"]
    values = {
        "currency": bom.currency,
        "configuration_id": bom.configuration_id,
        "configuration_name": bom.configuration_name,
        "date": day_iso(generated_at),
        "version": template.version,
    }
    header = [cell.format(**values) for cell in labels["header"]]
    lines = [
        [
            str(number),
            csv_report.text(line.part_no),
            csv_report.text(line.description),
            types[line.component_type],
            str(line.qty),
            decimal_pl(line.unit_cost, AMOUNT_PLACES),
            decimal_pl(line.line_value, AMOUNT_PLACES),
        ]
        for number, line in enumerate(bom.lines, start=1)
    ]
    total = ["", "", "", "", "", labels["total_label"], decimal_pl(bom.total_value, AMOUNT_PLACES)]
    footer = [[line.format(**values)] for line in labels["footer"]]
    return [header, *lines, total, *footer]


class BillOfMaterialsService:
    def __init__(self, session: AuditedSession) -> None:
        self.session = session

    def create(self, bom: BillOfMaterialsInput) -> Report:
        """Write `bom` as a CSV and store it as a new report of the caller (FR-02, FR-16)."""
        generated_at = datetime.now(UTC)
        started = time.perf_counter()
        template = csv_report.load(REPORT_TYPE, DOCUMENT)
        content = csv_report.write(rows(bom, template, generated_at), template.labels["columns"])
        return create_report(
            self.session,
            report_type=REPORT_TYPE,
            format_code=FORMAT,
            template_version=template.version,
            content=content,
            page_cnt=None,
            file_name=file_name(bom.configuration_id),
            generated_at=generated_at,
            render_ms=round((time.perf_counter() - started) * 1000),
        )
