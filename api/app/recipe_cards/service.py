"""Creating a recipe card: accept the input as a queued report, render it later as a PDF.

The input is kept only while the report is queued or generating and is never logged
(`app.reports.creation`, BR-09, NFR-11); the worker renders it with `render` (ADR-0002).
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.core.audit import AuditedSession
from app.recipe_cards.schemas import RecipeCardInput
from app.rendering import pdf
from app.rendering.formats import quantity_pl
from app.rendering.versions import current_version
from app.reports.creation import Rendered, accept_report, safe_file_name
from app.reports.models import Report

REPORT_TYPE = "recipe_card"
FORMAT = "pdf"
DOCUMENT = "card"

PRODUCT_TYPES = {"leave_on": "leave-on", "rinse_off": "rinse-off"}
"""How the product type is printed (SRC-05@v1)."""


def file_name(code: str, version: str) -> str:
    """`<code>_v<version>.pdf` as in SRC-01@v1 (`KN-07_v3.pdf`); other characters become `_`."""
    return safe_file_name(f"{code}_v{version}", FORMAT)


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
        """Accept `card` as a new queued report of the caller with the current template (FR-21, BR-05)."""
        return accept_report(
            self.session,
            report_type=REPORT_TYPE,
            format_code=FORMAT,
            template_version=current_version(REPORT_TYPE),
            file_name=file_name(card.code, card.version),
            input_json=card.model_dump(mode="json", by_alias=True),
            accepted_at=datetime.now(UTC),
        )


def render(input_json: dict[str, Any], template_version: int, generated_at: datetime) -> Rendered:
    """Render a stored recipe card input as a PDF with the template version recorded at acceptance."""
    card = RecipeCardInput.model_validate(input_json)
    rendered = pdf.render(REPORT_TYPE, DOCUMENT, context(card, generated_at), template_version)
    return Rendered(content=rendered.content, page_cnt=rendered.page_cnt)
