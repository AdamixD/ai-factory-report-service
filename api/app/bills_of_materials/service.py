"""Creating a bill of materials: write the input as the CSV of the current template, store the report.

The rows follow FR-06 and SRC-06@v1: the header with the input's currency, one row per line in
input order, the total row, then the configuration, the generation date and the template version.
Amounts have two decimals and a decimal comma, quantities are integers (FR-07); the consumer's
texts are written as sent, prefixed against formulas (`csv_report.text`), never interpreted. The
input is kept only while the report is queued or generating and is never logged (BR-09, NFR-11);
the worker renders it with `render` (ADR-0002).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.bills_of_materials.schemas import BillOfMaterialsInput
from app.core.audit import AuditedSession
from app.rendering import csv_report
from app.rendering.csv_report import CsvTemplate
from app.rendering.formats import day_iso, decimal_pl
from app.rendering.versions import current_version
from app.reports.creation import Rendered, accept_report, safe_file_name
from app.reports.models import Report

REPORT_TYPE = "bill_of_materials"
FORMAT = "csv"
DOCUMENT = "bom"
AMOUNT_PLACES = 2
"""FR-07: prices and values with two decimals."""


def file_name(configuration_id: str) -> str:
    """`<configurationId>.csv` (`cfg-0042.csv`); other characters become `_` (PO 2026-12-09)."""
    return safe_file_name(configuration_id, FORMAT)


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
        """Accept `bom` as a new queued report of the caller with the current template (FR-22, BR-05)."""
        return accept_report(
            self.session,
            report_type=REPORT_TYPE,
            format_code=FORMAT,
            template_version=current_version(REPORT_TYPE),
            file_name=file_name(bom.configuration_id),
            input_json=bom.model_dump(mode="json", by_alias=True),
            accepted_at=datetime.now(UTC),
        )


def render(input_json: dict[str, Any], template_version: int, generated_at: datetime) -> Rendered:
    """Write a stored bill of materials input as a CSV with the template version recorded at acceptance."""
    bom = BillOfMaterialsInput.model_validate(input_json)
    template = csv_report.load(REPORT_TYPE, DOCUMENT, template_version)
    content = csv_report.write(rows(bom, template, generated_at), template.labels["columns"])
    return Rendered(content=content, page_cnt=None)
