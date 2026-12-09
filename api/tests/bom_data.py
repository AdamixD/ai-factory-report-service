"""Test data of the bill of materials: SRC-04@v1's configuration in the canon's form (SC-001).

The canon corrects SRC-04@v1 (BillOfMaterialsInput): amounts are strings, every line has `qty`,
the line values and the total (4.96, the RAZEM of SRC-06@v1) are sent, and the sample's `type`,
`width` and `quantity` are gone. The expected file is SRC-06@v1 with the generation date of the
report and the template line FR-06 adds.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

SRC06 = Path(__file__).resolve().parents[2] / "docs/sources/SRC-06-bom-reference/v1/original.csv"
SRC06_DATE = "2026-11-21"

SRC04_BOM: dict[str, Any] = {
    "configurationId": "cfg-0042",
    "configurationName": "Premium 5 / Pro Grip",
    "currency": "EUR",
    "lines": [
        {
            "partNo": "HN-200",
            "description": "Handle Pro Grip",
            "componentType": "handle",
            "qty": 1,
            "unitCost": "3.10",
            "lineValue": "3.10",
        },
        {
            "partNo": "HD-P02",
            "description": "Pivot head M2",
            "componentType": "head",
            "qty": 1,
            "unitCost": "0.91",
            "lineValue": "0.91",
        },
        {
            "partNo": "BL-5",
            "description": "Blade set 5",
            "componentType": "blade_set",
            "qty": 1,
            "unitCost": "0.47",
            "lineValue": "0.47",
        },
        {
            "partNo": "CR-5P",
            "description": "Wkład 5 Premium",
            "componentType": "cartridge",
            "qty": 1,
            "unitCost": "0.36",
            "lineValue": "0.36",
        },
        {
            "partNo": "GD-CX",
            "description": "Comb guard CX",
            "componentType": "guard",
            "qty": 1,
            "unitCost": "0.12",
            "lineValue": "0.12",
        },
    ],
    "totalValue": "4.96",
}


def bom(**changes: Any) -> dict[str, Any]:
    """A deep copy of the SRC-04@v1 bill of materials with top-level `changes`."""
    found = copy.deepcopy(SRC04_BOM)
    found.update(changes)
    return found


def line(**changes: Any) -> dict[str, Any]:
    """A copy of the first line of SRC-04@v1 with `changes`."""
    return {**SRC04_BOM["lines"][0], **changes}


def single(**changes: Any) -> dict[str, Any]:
    """A bill of materials of one line with `changes` and a total equal to its value."""
    only = line(**changes)
    return bom(lines=[only], totalValue=only["lineValue"])


def expected_file(date: str, version: int = 1) -> bytes:
    """SRC-06@v1 generated on `date`, with the template line of FR-06."""
    reference = SRC06.read_bytes().decode("utf-8")
    dated = reference.replace(f"Wygenerowano: {SRC06_DATE};", f"Wygenerowano: {date};")
    return (dated + f"Szablon: bom v{version};;;;;;\n").encode("utf-8")
