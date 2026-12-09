"""Creating a recipe card: render the input with the current template, store the report and its file.

The input itself is never stored or logged (BR-09, NFR-05): only the rendered file and the
report's metadata are kept, in one transaction. A failed rendering stores nothing (BR-06).
"""

from __future__ import annotations

import logging
import re
import time
from datetime import UTC, datetime
from decimal import Decimal
from http import HTTPStatus

from app.core.audit import AuditedSession, user_key
from app.core.problems import DomainError
from app.limits import REPORT_FILE_LIMIT
from app.recipe_cards.schemas import RecipeCardInput
from app.rendering import pdf
from app.rendering.formats import quantity_pl
from app.reports import repository
from app.reports.models import Report, ReportFile
from app.reports.retention import RETENTION

logger = logging.getLogger(__name__)

REPORT_TYPE = "recipe_card"
FORMAT = "pdf"
DOCUMENT = "card"
FILE_TOO_LARGE = "file-too-large"
"""BR-13: the rendered file is over 10 MB."""

PRODUCT_TYPES = {"leave_on": "leave-on", "rinse_off": "rinse-off"}
"""How the product type is printed (SRC-05@v1)."""
UNSAFE_FILE_CHARACTERS = re.compile(r"[^A-Za-z0-9._-]")


def file_name(code: str, version: str) -> str:
    """`<code>_v<version>.pdf` as in SRC-01@v1 (`KN-07_v3.pdf`); other characters become `_`."""
    return UNSAFE_FILE_CHARACTERS.sub("_", f"{code}_v{version}") + ".pdf"


def context(card: RecipeCardInput, generated_at: datetime) -> dict[str, object]:
    """What template recipe-card prints: the input, its labels, the totals and the optional details (FR-20)."""
    items = [item for phase in card.phases for item in phase.items]
    batch = f"{quantity_pl(card.batch_size.value)} {card.batch_size.unit}"
    return {
        "card": card,
        "generated_at": generated_at,
        "product_type": PRODUCT_TYPES[card.product_type],
        "batch": batch,
        "total_percent": sum((item.percent for item in items), Decimal(0)),
        "total_mass": sum((item.mass_grams for item in items), Decimal(0)),
        "has_codes": any(item.raw_material_code is not None for item in items),
        "deviations": card.deviations or [],
    }


class RecipeCardService:
    def __init__(self, session: AuditedSession) -> None:
        self.session = session

    def create(self, card: RecipeCardInput) -> Report:
        """Render `card` as a PDF and store it as a new report of the caller (FR-01, FR-16)."""
        generated_at = datetime.now(UTC)
        started = time.perf_counter()
        rendered = pdf.render(REPORT_TYPE, DOCUMENT, context(card, generated_at))
        render_ms = round((time.perf_counter() - started) * 1000)
        size = len(rendered.content)
        if size > REPORT_FILE_LIMIT:
            logger.info("report_file_too_large", extra={"file_size_cnt": size, "page_cnt": rendered.page_cnt})
            raise DomainError(
                FILE_TOO_LARGE,
                f"The rendered file has {size} bytes; a report file is at most {REPORT_FILE_LIMIT} bytes.",
                HTTPStatus.UNPROCESSABLE_CONTENT,
            )
        report = Report(
            consumer_key=user_key(self.session),
            report_type_code=REPORT_TYPE,
            format_code=FORMAT,
            template_version_num=str(rendered.template_version),
            report_status_code="available",
            generation_ts=generated_at,
            expiry_ts=generated_at + RETENTION,
            page_cnt=rendered.page_cnt,
            file_name=file_name(card.code, card.version),
            file_size_cnt=size,
            file=ReportFile(file_bin=rendered.content),
        )
        repository.add_report(self.session, report)
        self.session.commit()
        logger.info(
            "report_created",
            extra={
                "report_uid": str(report.report_uid),
                "report_type_code": REPORT_TYPE,
                "page_cnt": rendered.page_cnt,
                "file_size_cnt": size,
                "render_ms": render_ms,
            },
        )
        return report
