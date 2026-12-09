"""The recipe card without a database: input rules, formats, file name and the rendered text (US-02)."""

from __future__ import annotations

import io
import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError
from pypdf import PdfReader

from app.recipe_cards.schemas import RecipeCardInput
from app.recipe_cards.service import context, file_name
from app.rendering import formats, pdf
from tests.recipe_card_data import HEADING, card, long_card

# SRC-05@v1 (docs/sources/SRC-05-recipe-card-reference/v1/content.md), line by line, as the card
# of SRC-03@v1 prints it. By the product owner's decisions (spec Clarifications; PO 2026-12-09)
# the sample's page header (its marker "WZÓR") and the note "(pozostałe składniki pominięte we
# wzorze)" are not printed and the template is v1; the line of the test ingredient is extra.
SRC05_LINES = [
    "Karta receptury",
    "Nr receptury KN-07 Wersja 3",
    "Nazwa Krem nawilżający 50 ml Typ produktu leave-on",
    "Wielkość szarży 5 kg Data zatwierdzenia 14.10.2026",
    "Skład",
    "Faza INCI Nazwa handlowa % w/w Masa [g] (5 kg)",
    "A Aqua Woda demineralizowana 72,23 3611,5",
    "A Glycerin Gliceryna 99,5% 5,00 250,0",
    "A Niacinamide Niacinamide PC 4,00 200,0",
    "B Caprylic/Capric Triglyceride MCT Oil 8,00 400,0",
    "B Cetearyl Alcohol Lanette O 3,00 150,0",
    "C Phenoxyethanol PHENOXETOL-P 0,90 45,0",
    "C Parfum Fresh Linen 22 0,20 10,0",
    "Razem 100,00 5000,0",
    HEADING,
    "Alergen (INCI) % w produkcie",
    "Linalool 0,0042",
    "Limonene 0,0031",
    "Zatwierdził: ................................................... (imię, nazwisko, podpis)",
    "Wygenerowano: 2026-11-21 09:14 · szablon recipe-card v1 · strona 1 z 1",
    "Lumena Cosmetics · dokument wewnętrzny · nie udostępniać poza R&D",
]
GENERATED = datetime(2026, 11, 21, 8, 14, tzinfo=UTC)  # 09:14 in Warsaw, as SRC-05@v1 prints


def text_of(content: bytes) -> str:
    """The text of every page of a PDF, its whitespace collapsed to single spaces."""
    pages = PdfReader(io.BytesIO(content)).pages
    return " ".join(" ".join(page.extract_text().split()) for page in pages)


def rendered(data: dict[str, Any], generated_at: datetime = GENERATED) -> pdf.RenderedPdf:
    return pdf.render("recipe_card", "card", context(RecipeCardInput.model_validate(data), generated_at))


def test_the_card_of_src03_prints_every_line_of_src05() -> None:
    result = rendered(card())
    text = text_of(result.content)
    missing = [line for line in SRC05_LINES if line not in text]
    assert missing == []
    assert "C Test Ingredient Składnik testowy 6,67 333,5" in text
    assert "WZÓR" not in text
    assert result.page_cnt == 1
    assert result.template_version == 1


def test_without_a_heading_the_allergens_are_listed_without_it() -> None:
    text = text_of(rendered(card(allergenHeading=None)).content)
    assert HEADING not in text
    assert "Linalool 0,0042" in text


def test_without_allergens_the_section_is_left_out() -> None:
    text = text_of(rendered(card(allergens=[])).content)
    assert HEADING not in text
    assert "Alergen (INCI)" not in text


def test_a_long_card_numbers_every_page() -> None:
    result = rendered(long_card(200))
    text = text_of(result.content)
    assert result.page_cnt > 1
    for page in range(1, result.page_cnt + 1):
        assert f"strona {page} z {result.page_cnt}" in text


def test_the_input_is_escaped_in_the_document() -> None:
    text = text_of(rendered(card(name="<b>Krem</b> & <img src='http://example.invalid/x'>")).content)
    assert "<b>Krem</b> & <img src=" in text  # printed as text: no markup, nothing fetched


def test_the_current_template_is_the_highest_version() -> None:
    assert pdf.current_version("recipe_card") == 1
    with pytest.raises(pdf.TemplateNotFound):
        pdf.current_version("no_such_report")


@pytest.mark.parametrize(
    ("value", "places", "printed"),
    [
        ("72.23", 2, "72,23"),
        ("0.900", 2, "0,90"),
        ("0.125", 2, "0,13"),
        ("100", 2, "100,00"),
        ("3611.5", 1, "3611,5"),
        ("12345.67", 1, "12345,7"),
        ("0.0042", 4, "0,0042"),
    ],
)
def test_decimals_print_with_a_comma_rounded_half_up(value: str, places: int, printed: str) -> None:
    assert formats.decimal_pl(Decimal(value), places) == printed


@pytest.mark.parametrize(("value", "printed"), [("5", "5"), ("5.000", "5"), ("2.50", "2,5"), ("10", "10")])
def test_a_batch_size_prints_without_trailing_zeros(value: str, printed: str) -> None:
    assert formats.quantity_pl(Decimal(value)) == printed


def test_dates_and_times_print_as_src05() -> None:
    assert formats.date_pl(datetime(2026, 10, 14).date()) == "14.10.2026"
    assert formats.moment_pl(GENERATED) == "2026-11-21 09:14"
    assert formats.moment_pl(datetime(2026, 7, 1, 8, 0, tzinfo=UTC)) == "2026-07-01 10:00"


@pytest.mark.parametrize(
    ("code", "version", "name"),
    [("KN-07", "3", "KN-07_v3.pdf"), ("KN 07/ä", "3.1", "KN_07___v3.1.pdf"), ("A", "1", "A_v1.pdf")],
)
def test_the_file_name_is_code_and_version(code: str, version: str, name: str) -> None:
    assert file_name(code, version) == name
    assert re.fullmatch(r"[A-Za-z0-9._-]+", name)


def test_the_totals_sum_the_received_values() -> None:
    found = context(RecipeCardInput.model_validate(card()), GENERATED)
    assert found["total_percent"] == Decimal(100)
    assert found["total_mass"] == Decimal("5000.0")
    assert found["batch"] == "5 kg"
    assert found["product_type"] == "leave-on"


def codes(data: dict[str, Any]) -> set[tuple[str, str]]:
    """(pointer, code) of every error of `data`, as the API reports them."""
    with pytest.raises(ValidationError) as caught:
        RecipeCardInput.model_validate(data)
    return {
        ("/" + "/".join(str(part) for part in error["loc"]), error["type"]) for error in caught.value.errors()
    }


def test_the_src03_card_is_valid() -> None:
    assert RecipeCardInput.model_validate(card()).code == "KN-07"


def test_a_date_must_be_a_json_date() -> None:
    assert ("/approvedAt", "date_type") in codes(card(approvedAt=20261014))
    assert ("/approvedAt", "date_type") in codes(card(approvedAt="2026-10-14T00:00:00Z"))
    assert ("/approvedAt", "date_from_datetime_parsing") in codes(card(approvedAt="2026-13-01")) or (
        "/approvedAt",
        "date_parsing",
    ) in codes(card(approvedAt="2026-13-01"))
