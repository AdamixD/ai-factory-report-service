"""The recipe card without a database: input rules, formats, file name and the rendered text (US-02)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.recipe_cards.schemas import RecipeCardInput
from app.recipe_cards.service import context, file_name
from app.rendering import formats, pdf, versions
from tests.recipe_card_data import DEVIATIONS, HEADING, card, full_card, long_card, text_of

# SRC-05@v1 (docs/sources/SRC-05-recipe-card-reference/v1/content.md), line by line, as the card
# of SRC-03@v1 prints it. By the product owner's decisions (spec Clarifications, 2026-12-09)
# the sample's page header (its marker "WZÓR") and the note "(pozostałe składniki pominięte we
# wzorze)" are not printed; the line of the test ingredient is extra. Since US-05 the current
# template is v2, which lays out a card without the optional details as v1 did.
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
    "Wygenerowano: 2026-11-21 09:14 · szablon recipe-card v2 · strona 1 z 1",
    "Lumena Cosmetics · dokument wewnętrzny · nie udostępniać poza R&D",
]
GENERATED = datetime(2026, 11, 21, 8, 14, tzinfo=UTC)  # 09:14 in Warsaw, as SRC-05@v1 prints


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
    assert result.template_version == 2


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
    assert versions.current_version("recipe_card") == 2
    with pytest.raises(versions.TemplateNotFound):
        versions.current_version("no_such_report")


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
    assert ("/approvedAt", "date_from_datetime_parsing") in codes(card(approvedAt="2026-13-01"))


# US-05: the optional details of FR-20 (CR-002), template v2 (spec 029, Clarifications PO 2026-12-09).

NEW_ELEMENTS = ["Kod surowca", "Odchylenia", "Dotyczy", "Wersja nieaktualna", "Zastąpiona przez", "(podpis)"]


def test_a_full_card_prints_every_detail() -> None:
    result = rendered(full_card())
    text = text_of(result.content)
    assert result.template_version == 2
    assert "Faza INCI Nazwa handlowa Kod surowca % w/w Masa [g] (5 kg)" in text
    assert "A Aqua Woda demineralizowana RM-A01 72,23 3611,5" in text
    assert "C Test Ingredient Składnik testowy RM-C03 6,67 333,5" in text
    assert "Razem 100,00 5000,0" in text
    assert "Zatwierdził: Anna Nowak" in text
    assert "(podpis)" in text
    assert "(imię, nazwisko, podpis)" not in text
    assert "Wersja nieaktualna \N{EN DASH} zastąpiona wersją 4" in text
    assert "Zastąpiona przez wersja 4" in text
    order = [text.index(marker) for marker in ["Karta receptury", "Wersja nieaktualna", "Nr receptury"]]
    assert order == sorted(order)  # the banner stands under the title, above the header


def test_the_deviations_follow_the_allergens_in_input_order() -> None:
    text = text_of(rendered(full_card()).content)
    rows = [f"{deviation['subject']} {deviation['description']}" for deviation in DEVIATIONS]
    positions = [
        text.index(marker) for marker in ["Limonene 0,0031", "Odchylenia Dotyczy Opis", *rows, "Zatwierdził:"]
    ]
    assert positions == sorted(positions)


def test_a_code_on_some_items_leaves_the_others_empty() -> None:
    data = card()
    data["phases"][0]["items"][0]["rawMaterialCode"] = "RM-0001"
    text = text_of(rendered(data).content)
    assert "Kod surowca" in text
    assert "A Aqua Woda demineralizowana RM-0001 72,23 3611,5" in text
    assert "A Glycerin Gliceryna 99,5% 5,00 250,0" in text


def test_the_banner_and_row_need_a_superseding_version() -> None:
    text = text_of(rendered(full_card(supersededBy=None)).content)
    assert "Wersja nieaktualna" not in text
    assert "Zastąpiona przez" not in text
    assert "Kod surowca" in text


def null_details() -> dict[str, Any]:
    """The SRC-03@v1 card with each of the four optional details sent as null, on every item too."""
    data = card(approverName=None, supersededBy=None, deviations=None)
    for phase in data["phases"]:
        for item in phase["items"]:
            item["rawMaterialCode"] = None
    return data


@pytest.mark.parametrize(
    "data",
    [
        card(),
        card(approverName=None, supersededBy=None, deviations=None),
        card(deviations=[]),
        null_details(),
    ],
)
def test_without_the_details_the_card_is_laid_out_as_src05(data: dict[str, Any]) -> None:
    result = rendered(data)
    text = text_of(result.content)
    assert [line for line in SRC05_LINES if line not in text] == []
    assert [element for element in NEW_ELEMENTS if element in text] == []
    assert result.template_version == 2


def test_the_context_defaults_the_optional_details() -> None:
    assert context(RecipeCardInput.model_validate(card(deviations=[])), GENERATED)["deviations"] == []
    assert context(RecipeCardInput.model_validate(card()), GENERATED)["has_codes"] is False


def words(length: int, word: str = "abcd") -> str:
    """A text of exactly `length` characters made of `word`s, so a wrapped line keeps every word."""
    return (f"{word} " * length)[: length - 1] + "z"


def test_texts_at_their_limits_print_in_full() -> None:
    subject, description, approver = words(200, "subj"), words(500, "desc"), words(200, "appr")
    deviations = [{"subject": subject, "description": "-"}, {"subject": "-", "description": description}]
    deviations += [{"subject": f"Dotyczy {number:02d}", "description": words(500)} for number in range(2, 50)]
    data = full_card(approverName=approver, supersededBy="9" * 50, deviations=deviations)
    data["phases"][0]["items"][0]["rawMaterialCode"] = "X" * 50
    result = rendered(data)
    text = text_of(result.content)
    # A wrapped cell's lines interleave with its row's other cell, so the texts are compared without
    # spaces, and the subject without its row's "-".
    joined = text.replace(" ", "")
    assert result.page_cnt > 1
    assert all(f"Dotyczy {number:02d}" in text for number in range(2, 50))
    assert approver.replace(" ", "") in joined
    assert description.replace(" ", "") in joined
    assert subject.replace(" ", "") in joined.replace("-", "")
    assert "9" * 50 in joined
    assert "X" * 50 in joined
    for page in range(1, result.page_cnt + 1):
        assert f"strona {page} z {result.page_cnt}" in text


def test_the_details_are_escaped_in_the_document() -> None:
    markup = "<b>Anna</b> & <img src='http://example.invalid/x'>"
    data = full_card(
        approverName=markup,
        supersededBy="<i>4</i>",
        deviations=[{"subject": "<b>S</b>", "description": "<i>D</i> & <br>"}],
    )
    data["phases"][0]["items"][0]["rawMaterialCode"] = "<u>RM</u>"
    text = text_of(rendered(data).content)
    assert "Zatwierdził: <b>Anna</b> & <img src=" in text
    assert "zastąpiona wersją <i>4</i>" in text
    assert "Dotyczy Opis <b>S</b> <i>D</i> & <br>" in text
    assert "<u>RM</u>" in text.replace(" ", "")  # the narrow code column may wrap it


def test_every_detail_is_valid_at_its_limits() -> None:
    deviations = [{"subject": "s" * 200, "description": "d" * 500}] * 50
    data = full_card(approverName="a" * 200, supersededBy="v" * 50, deviations=deviations)
    data["phases"][0]["items"][0]["rawMaterialCode"] = "r" * 50
    found = RecipeCardInput.model_validate(data)
    assert found.deviations is not None
    assert len(found.deviations) == 50


CODE = "/phases/0/items/0/rawMaterialCode"


def with_code(value: object) -> dict[str, Any]:
    data = card()
    data["phases"][0]["items"][0]["rawMaterialCode"] = value
    return data


@pytest.mark.parametrize(
    ("data", "pointer", "code"),
    [
        (with_code(""), CODE, "string_too_short"),
        (with_code("r" * 51), CODE, "string_too_long"),
        (with_code(7), CODE, "string_type"),
        (card(approverName=""), "/approverName", "string_too_short"),
        (card(approverName="a" * 201), "/approverName", "string_too_long"),
        (card(approverName=7), "/approverName", "string_type"),
        (card(supersededBy=""), "/supersededBy", "string_too_short"),
        (card(supersededBy="v" * 51), "/supersededBy", "string_too_long"),
        (card(supersededBy=4), "/supersededBy", "string_type"),
        (card(deviations=[{"subject": "s", "description": "d"}] * 51), "/deviations", "too_long"),
        (card(deviations={"subject": "s", "description": "d"}), "/deviations", "list_type"),
        (card(deviations=[{"description": "d"}]), "/deviations/0/subject", "missing"),
        (card(deviations=[{"subject": "s"}]), "/deviations/0/description", "missing"),
        (card(deviations=[{"subject": "", "description": "d"}]), "/deviations/0/subject", "string_too_short"),
        (
            card(deviations=[{"subject": "s", "description": ""}]),
            "/deviations/0/description",
            "string_too_short",
        ),
        (card(deviations=[{"subject": "s", "description": 1}]), "/deviations/0/description", "string_type"),
        (
            card(deviations=[{"subject": "s" * 201, "description": "d"}]),
            "/deviations/0/subject",
            "string_too_long",
        ),
        (
            card(deviations=[{"subject": "s", "description": "d" * 501}]),
            "/deviations/0/description",
            "string_too_long",
        ),
        (card(deviations=[{"subject": 1, "description": "d"}]), "/deviations/0/subject", "string_type"),
        (
            card(deviations=[{"subject": "s", "description": "d", "rule": "x"}]),
            "/deviations/0/rule",
            "extra_forbidden",
        ),
    ],
)
def test_an_invalid_detail_names_its_field(data: dict[str, Any], pointer: str, code: str) -> None:
    assert codes(data) == {(pointer, code)}
