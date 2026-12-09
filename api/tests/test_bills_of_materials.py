"""The bill of materials without a database: input rules, rows, bytes, quoting and formulas (US-04)."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.bills_of_materials.schemas import BillOfMaterialsInput
from app.bills_of_materials.service import DOCUMENT, REPORT_TYPE, file_name, rows
from app.rendering import csv_report, formats
from app.rendering.versions import current_version
from tests.bom_data import SRC06_DATE, bom, expected_file, line, single

GENERATED = datetime(2026, 11, 21, 8, 14, tzinfo=UTC)  # 2026-11-21 in Warsaw, as SRC-06@v1 prints


def written(data: dict[str, Any], generated_at: datetime = GENERATED) -> bytes:
    template = csv_report.load(REPORT_TYPE, DOCUMENT)
    found = rows(BillOfMaterialsInput.model_validate(data), template, generated_at)
    return csv_report.write(found, template.labels["columns"])


def read(content: bytes) -> list[list[str]]:
    """The rows of a file as a standard CSV reader with ";" returns them."""
    return list(csv.reader(io.StringIO(content.decode("utf-8"), newline=""), delimiter=";"))


def test_the_reference_configuration_is_the_reference_file() -> None:
    assert written(bom()) == expected_file(SRC06_DATE)


def test_the_file_has_no_byte_order_mark_and_ends_with_a_newline() -> None:
    content = written(bom())
    assert not content.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in content
    assert content.endswith(b";;;;;;\n")
    assert not content.endswith(b"\n\n")


def test_the_current_template_is_version_1() -> None:
    assert current_version(REPORT_TYPE) == 1
    assert csv_report.load(REPORT_TYPE, DOCUMENT).version == 1


def test_every_row_has_seven_columns() -> None:
    assert {len(row) for row in read(written(bom()))} == {7}


def test_the_currency_names_the_amount_headings() -> None:
    header = read(written(bom(currency="PLN")))[0]
    assert header[5:] == ["Cena jedn. [PLN]", "Wartość [PLN]"]


@pytest.mark.parametrize(
    ("component_type", "label"),
    [
        ("handle", "rączka"),
        ("head", "głowica"),
        ("blade_set", "ostrza"),
        ("cartridge", "wkład"),
        ("guard", "osłona"),
    ],
)
def test_each_component_type_prints_its_polish_label(component_type: str, label: str) -> None:
    assert read(written(single(componentType=component_type)))[1][3] == label


@pytest.mark.parametrize(
    ("amount", "printed"),
    [
        ("12.5", "12,50"),
        ("0", "0,00"),
        ("1234.5", "1234,50"),
        ("12", "12,00"),
        ("99999999.99", "99999999,99"),
    ],
)
def test_amounts_have_two_decimals_a_comma_and_no_thousands_separator(amount: str, printed: str) -> None:
    found = read(written(single(unitCost=amount, lineValue=amount)))
    assert found[1][5:] == [printed, printed]
    assert found[2] == ["", "", "", "", "", "RAZEM", printed]


def test_a_quantity_prints_as_an_integer() -> None:
    assert read(written(single(qty=12)))[1][4] == "12"
    assert read(written(single(qty=3.0)))[1][4] == "3"


def test_lines_are_numbered_in_input_order() -> None:
    found = read(written(bom()))
    assert [row[0] for row in found[1:6]] == ["1", "2", "3", "4", "5"]
    assert [row[1] for row in found[1:6]] == ["HN-200", "HD-P02", "BL-5", "CR-5P", "GD-CX"]


@pytest.mark.parametrize(
    ("generated_at", "day"),
    [
        (datetime(2026, 11, 20, 22, 59, tzinfo=UTC), "2026-11-20"),  # 23:59 in Warsaw (CET)
        (datetime(2026, 11, 20, 23, 0, tzinfo=UTC), "2026-11-21"),  # midnight in Warsaw
        (datetime(2026, 6, 30, 22, 0, tzinfo=UTC), "2026-07-01"),  # midnight in Warsaw (CEST)
    ],
)
def test_the_generation_date_is_the_day_in_warsaw(generated_at: datetime, day: str) -> None:
    assert read(written(bom(), generated_at))[-2][0] == f"Wygenerowano: {day}"
    assert formats.day_iso(generated_at) == day


def test_the_footer_names_the_configuration_and_the_template() -> None:
    found = read(written(bom()))
    assert [row[0] for row in found[-3:]] == [
        "Konfiguracja: cfg-0042 Premium 5 / Pro Grip",
        f"Wygenerowano: {SRC06_DATE}",
        "Szablon: bom v1",
    ]


@pytest.mark.parametrize(
    ("configuration_id", "name"),
    [
        ("cfg-0042", "cfg-0042.csv"),
        ("cfg 42/a", "cfg_42_a.csv"),
        ("ä/ö", "___.csv"),
        ("v1.2_x", "v1.2_x.csv"),
    ],
)
def test_the_file_name_is_the_configuration_id(configuration_id: str, name: str) -> None:
    assert file_name(configuration_id) == name


# User story 4: text in the file is safe to open (FR-06; PO 2026-12-09, Q2 and Q3).


@pytest.mark.parametrize(
    ("description", "cell"),
    [
        ('Blade; "Pro" 5', '"Blade; ""Pro"" 5"'),
        ("two\nlines", '"two\nlines"'),
        ("carriage\rreturn", '"carriage\rreturn"'),
        ("plain text", "plain text"),
        ("Wkład żółty", "Wkład żółty"),
    ],
)
def test_a_text_is_quoted_only_when_it_needs_it(description: str, cell: str) -> None:
    content = written(single(description=description)).decode("utf-8")
    assert content.partition("\n")[2].startswith(f"1;HN-200;{cell};rączka;")
    assert read(content.encode("utf-8"))[1][2] == description


@pytest.mark.parametrize("start", ["=", "+", "-", "@", "\t", "\r"])
def test_a_text_that_starts_like_a_formula_gets_an_apostrophe(start: str) -> None:
    found = read(written(single(partNo=f"{start}1+1", description=f"{start}SUM(A1)")))[1]
    assert found[1] == f"'{start}1+1"
    assert found[2] == f"'{start}SUM(A1)"
    assert len(found) == 7


def test_a_formula_with_a_semicolon_is_prefixed_then_quoted() -> None:
    content = written(single(description='=HYPERLINK("x";"y")')).decode("utf-8")
    assert '"\'=HYPERLINK(""x"";""y"")"' in content
    assert read(content.encode("utf-8"))[1][2] == '\'=HYPERLINK("x";"y")'


def test_the_footer_cells_start_with_their_label() -> None:
    found = read(written(bom(configurationId="-1", configurationName="=cmd; x")))
    assert found[-3] == ["Konfiguracja: -1 =cmd; x", "", "", "", "", "", ""]


@pytest.mark.parametrize("text", ["   ", " Handle Pro Grip", "Handle Pro Grip  "])
def test_a_text_is_written_as_sent_without_trimming(text: str) -> None:
    data = bom(configurationName=text, lines=[line(partNo=text, description=text)], totalValue="3.10")
    found = read(written(data))
    assert found[1][1:3] == [text, text]
    assert found[-3][0] == f"Konfiguracja: cfg-0042 {text}"


def test_amounts_never_get_an_apostrophe() -> None:
    assert csv_report.text("0,91") == "0,91"
    assert read(written(bom()))[1][5] == "3,10"


def test_texts_at_their_limits_are_written_in_full() -> None:
    long_line = line(partNo="P" * 50, description="Ł" * 200)
    data = bom(
        configurationId="C" * 50, configurationName="N" * 200, lines=[long_line] * 200, totalValue="620.00"
    )
    found = read(written(data))
    assert len(found) == 1 + 200 + 1 + 3
    assert found[1][1:3] == ["P" * 50, "Ł" * 200]
    assert found[-3][0] == f"Konfiguracja: {'C' * 50} {'N' * 200}"


def test_a_row_wider_than_the_template_is_refused() -> None:
    with pytest.raises(ValueError, match="8 cells"):
        csv_report.write([["x"] * 8], 7)


# User story 2: inconsistent or invalid inputs are refused (FR-08, FR-10).


def codes(data: dict[str, Any]) -> set[tuple[str, str]]:
    """(pointer, code) of every error of `data`, as the API reports them."""
    with pytest.raises(ValidationError) as caught:
        BillOfMaterialsInput.model_validate(data)
    return {
        ("/" + "/".join(str(part) for part in error["loc"]), error["type"]) for error in caught.value.errors()
    }


def test_the_reference_input_is_valid() -> None:
    found = BillOfMaterialsInput.model_validate(bom())
    assert found.total_value == Decimal("4.96")
    assert [item.component_type for item in found.lines] == [
        "handle",
        "head",
        "blade_set",
        "cartridge",
        "guard",
    ]


def test_a_total_one_cent_off_points_at_the_total() -> None:
    assert codes(bom(totalValue="4.95")) == {("/totalValue", "total-not-sum-of-lines")}
    assert codes(bom(totalValue="4.97")) == {("/totalValue", "total-not-sum-of-lines")}


def test_a_total_is_compared_exactly_without_rounding() -> None:
    assert BillOfMaterialsInput.model_validate(
        bom(lines=[line(unitCost="12.5", lineValue="12.5")], totalValue="12.50")
    )
    assert BillOfMaterialsInput.model_validate(bom(lines=[line(unitCost="0", lineValue="0")], totalValue="0"))


def test_a_line_value_is_not_recomputed() -> None:
    data = single(qty=3, unitCost="1.00", lineValue="2.00")
    assert BillOfMaterialsInput.model_validate(data).lines[0].line_value == Decimal("2.00")


def test_with_an_invalid_line_the_total_is_not_checked() -> None:
    assert codes(bom(lines=[line(lineValue=5)], totalValue="9.99")) == {
        ("/lines/0/lineValue", "decimal_string_type")
    }


def test_every_field_is_valid_at_its_limits() -> None:
    data = bom(
        configurationId="C" * 50,
        configurationName="N" * 200,
        lines=[line(partNo="P" * 50, description="D" * 200)],
    )
    data["totalValue"] = data["lines"][0]["lineValue"]
    assert BillOfMaterialsInput.model_validate(data)
    assert BillOfMaterialsInput.model_validate(bom(lines=[line()] * 200, totalValue="620.00"))


@pytest.mark.parametrize(
    ("data", "pointer", "code"),
    [
        (bom(type="bom"), "/type", "extra_forbidden"),
        (single(width="1.65 in"), "/lines/0/width", "extra_forbidden"),
        (single(quantity=1), "/lines/0/quantity", "extra_forbidden"),
        (bom(configurationId=""), "/configurationId", "string_too_short"),
        (bom(configurationId="C" * 51), "/configurationId", "string_too_long"),
        (bom(configurationName=""), "/configurationName", "string_too_short"),
        (bom(configurationName="N" * 201), "/configurationName", "string_too_long"),
        (bom(configurationId=42), "/configurationId", "string_type"),
        (bom(currency="eur"), "/currency", "string_pattern_mismatch"),
        (bom(currency="EURO"), "/currency", "string_pattern_mismatch"),
        (single(partNo=""), "/lines/0/partNo", "string_too_short"),
        (single(partNo="P" * 51), "/lines/0/partNo", "string_too_long"),
        (single(description="D" * 201), "/lines/0/description", "string_too_long"),
        (single(componentType="spring"), "/lines/0/componentType", "literal_error"),
        (single(qty=0), "/lines/0/qty", "greater_than_equal"),
        (single(qty="1"), "/lines/0/qty", "int_type"),
        (single(qty=1.5), "/lines/0/qty", "int_type"),
        (single(qty=True), "/lines/0/qty", "int_type"),
        (single(unitCost=3.1), "/lines/0/unitCost", "decimal_string_type"),
        (single(unitCost="3,10"), "/lines/0/unitCost", "decimal_string_pattern"),
        (single(unitCost="3.105"), "/lines/0/unitCost", "decimal_string_pattern"),
        (single(unitCost="-1.00"), "/lines/0/unitCost", "decimal_string_pattern"),
        (bom(lines=[]), "/lines", "too_short"),
        (bom(lines=[line()] * 201, totalValue="623.10"), "/lines", "too_long"),
        (bom(totalValue=4.96), "/totalValue", "decimal_string_type"),
    ],
)
def test_an_invalid_field_is_named(data: dict[str, Any], pointer: str, code: str) -> None:
    assert codes(data) == {(pointer, code)}


@pytest.mark.parametrize("field", ["configurationId", "configurationName", "currency", "lines", "totalValue"])
def test_a_missing_field_is_named(field: str) -> None:
    data = bom()
    del data[field]
    assert codes(data) == {(f"/{field}", "missing")}


@pytest.mark.parametrize("field", ["partNo", "description", "componentType", "qty", "unitCost", "lineValue"])
def test_a_missing_line_field_is_named(field: str) -> None:
    data = single()
    del data["lines"][0][field]
    assert ("/lines/0/" + field, "missing") in codes(data)
