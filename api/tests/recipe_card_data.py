"""Test data of the recipe card: SRC-03@v1's formula in the canon's form (SC-003).

Aqua takes 72.23 as in SRC-05@v1, and one test ingredient of 6.67 stands for the components
SRC-05@v1 leaves out, so the shares sum to 100; the masses are those of SRC-05@v1 for 5 kg.
"""

from __future__ import annotations

import copy
import io
from typing import Any

from pypdf import PdfReader

HEADING = "Alergeny do deklaracji (leave-on, próg 0,001 %)"

SRC03_CARD: dict[str, Any] = {
    "code": "KN-07",
    "name": "Krem nawilżający 50 ml",
    "version": "3",
    "productType": "leave_on",
    "approvedAt": "2026-10-14",
    "batchSize": {"value": "5", "unit": "kg"},
    "phases": [
        {
            "phase": "A",
            "name": "faza wodna",
            "items": [
                {
                    "inci": "Aqua",
                    "tradeName": "Woda demineralizowana",
                    "percent": "72.23",
                    "massGrams": "3611.5",
                },
                {"inci": "Glycerin", "tradeName": "Gliceryna 99,5%", "percent": "5.00", "massGrams": "250.0"},
                {
                    "inci": "Niacinamide",
                    "tradeName": "Niacinamide PC",
                    "percent": "4.00",
                    "massGrams": "200.0",
                },
            ],
        },
        {
            "phase": "B",
            "name": "faza olejowa",
            "items": [
                {
                    "inci": "Caprylic/Capric Triglyceride",
                    "tradeName": "MCT Oil",
                    "percent": "8.00",
                    "massGrams": "400.0",
                },
                {
                    "inci": "Cetearyl Alcohol",
                    "tradeName": "Lanette O",
                    "percent": "3.00",
                    "massGrams": "150.0",
                },
            ],
        },
        {
            "phase": "C",
            "name": "cool-down",
            "items": [
                {
                    "inci": "Phenoxyethanol",
                    "tradeName": "PHENOXETOL-P",
                    "percent": "0.900",
                    "massGrams": "45.0",
                },
                {"inci": "Parfum", "tradeName": "Fresh Linen 22", "percent": "0.200", "massGrams": "10.0"},
                {
                    "inci": "Test Ingredient",
                    "tradeName": "Składnik testowy",
                    "percent": "6.67",
                    "massGrams": "333.5",
                },
            ],
        },
    ],
    "allergens": [
        {"inci": "Linalool", "percentInProduct": "0.0042"},
        {"inci": "Limonene", "percentInProduct": "0.0031"},
    ],
    "allergenHeading": HEADING,
}


def card(**changes: Any) -> dict[str, Any]:
    """A deep copy of the SRC-03@v1 card with top-level `changes`."""
    found = copy.deepcopy(SRC03_CARD)
    found.update(changes)
    return found


DEVIATIONS = [
    {
        "subject": "Phenoxyethanol",
        "description": "0,90 % ponad limit wewnętrzny 0,80 %; zgoda kierownika R&D.",
    },
    {
        "subject": "Parfum",
        "description": "Kompozycja zapachowa spoza listy preferowanej; zgoda kierownika R&D.",
    },
]
"""Two deviations of a fictitious approval, in the order the card prints them."""


def full_card(**changes: Any) -> dict[str, Any]:
    """The SRC-03@v1 card with every optional detail of FR-20: a code on each item, the approver's
    name, two deviations and the superseding version; then top-level `changes`."""
    found = card(approverName="Anna Nowak", supersededBy="4", deviations=copy.deepcopy(DEVIATIONS))
    for phase in found["phases"]:
        for number, item in enumerate(phase["items"], start=1):
            item["rawMaterialCode"] = f"RM-{phase['phase']}{number:02d}"
    found.update(changes)
    return found


def long_card(items: int) -> dict[str, Any]:
    """A card whose composition has `items` lines in phases of up to 50, shares summing to 100."""
    lines = [
        {
            "inci": f"Ingredient {number:03d}",
            "tradeName": f"Trade name {number:03d}",
            "percent": "0",
            "massGrams": "1.00",
        }
        for number in range(items)
    ]
    lines[0]["percent"] = "100"
    phases = [
        {"phase": chr(ord("A") + start // 50), "name": "faza", "items": lines[start : start + 50]}
        for start in range(0, items, 50)
    ]
    return card(phases=phases)


def text_of(content: bytes) -> str:
    """The text of every page of a PDF, its whitespace collapsed to single spaces."""
    pages = PdfReader(io.BytesIO(content)).pages
    return " ".join(" ".join(page.extract_text().split()) for page in pages)
