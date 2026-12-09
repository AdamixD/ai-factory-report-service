"""The licence gate (ai-factory-core ADR-0024, core specs 195 and 330); managed by core."""

from __future__ import annotations

import email.message
from pathlib import Path

from scripts import check_licenses


class FakeDistribution:
    def __init__(self, name: str, version: str, expression: str | None) -> None:
        self.name, self.version = name, version
        self.metadata = email.message.Message()
        if expression:
            self.metadata["License-Expression"] = expression


def exception(package: str, licence: str) -> check_licenses.LicenceException:
    return check_licenses.LicenceException(
        package,
        licence,
        "used unmodified",
        f"https://example.invalid/{package}/LICENSE",
        "a reviewer",
        "2026-12-08",
    )


def test_a_licence_outside_the_allowlist_is_named() -> None:
    dists = [
        FakeDistribution("good", "1.0", "MIT"),
        FakeDistribution("copyleft", "2.1", "LGPL-3.0-only"),
        FakeDistribution("tool", "3.0", "MPL-2.0"),
        FakeDistribution("unknown", "0.1", None),
    ]
    found = check_licenses.problems(dists, runtime={"good", "copyleft"})  # type: ignore[arg-type]
    assert found == [
        "copyleft==2.1 (runtime): licence 'LGPL-3.0-only' is not allowed (ADR-0024)",
        "unknown==0.1 (development): no licence in its metadata; review it and add it to "
        "licence-exceptions.toml",
    ]


def test_licence_expressions() -> None:
    assert check_licenses.allowed("MIT OR GPL-3.0", dev=False)
    assert not check_licenses.allowed("MIT AND GPL-3.0", dev=False)
    assert check_licenses.allowed("MPL-2.0", dev=True)
    assert not check_licenses.allowed("MPL-2.0", dev=False)


def test_mit_cmu_is_permissive_and_mpl_1_1_is_for_tools() -> None:
    """Core #319 (Pillow's MIT-CMU) and #324 (MPL-1.1 beside MPL-2.0)."""
    assert check_licenses.allowed("MIT-CMU", dev=False)
    assert check_licenses.allowed("MPL-1.1", dev=True)
    assert not check_licenses.allowed("MPL-1.1", dev=False)


def test_a_disjunctive_licence_passes_through_an_exception_for_one_of_its_sides() -> None:
    """Core #324: pyphen's `GPL-2.0-or-later OR LGPL-2.1-or-later OR MPL-1.1`, taken under MPL-1.1."""
    expression = "GPL-2.0-or-later OR LGPL-2.1-or-later OR MPL-1.1"
    dists = [FakeDistribution("pyphen", "0.19.0", expression), FakeDistribution("other", "1.0", expression)]
    exceptions = {"pyphen==0.19.0": exception("pyphen==0.19.0", "MPL-1.1")}
    runtime = {"pyphen", "other"}
    found = check_licenses.problems(dists, runtime, exceptions)  # type: ignore[arg-type]
    assert found == [f"other==1.0 (runtime): licence {expression!r} is not allowed (ADR-0024)"]


def test_an_exception_whose_licence_is_not_a_side_is_refused() -> None:
    dists = [FakeDistribution("pyphen", "0.20.0", "GPL-3.0-or-later")]
    exceptions = {"pyphen==0.20.0": exception("pyphen==0.20.0", "MPL-1.1")}
    found = check_licenses.problems(dists, {"pyphen"}, exceptions)  # type: ignore[arg-type]
    assert found == [
        "pyphen==0.20.0 (runtime): the exception chooses 'MPL-1.1', which is not a side of its licence "
        "'GPL-3.0-or-later'; review it again (licence-exceptions.toml)"
    ]


def test_the_exceptions_file_is_read_and_checked(tmp_path: Path) -> None:
    path = tmp_path / "licence-exceptions.toml"
    assert check_licenses.load_exceptions(path) == ({}, [])  # no file: no exceptions
    path.write_text(
        "[[exception]]\n"
        'package = "pyphen==0.19.0"\nlicence = "MPL-1.1"\nreason = "used unmodified"\n'
        'evidence = "https://github.com/Kozea/Pyphen/blob/0.19.0/LICENSE"\n'
        'accepted-by = "a reviewer"\naccepted-on = 2026-12-08\n'
        "[[exception]]\n"
        'package = "pillow"\nlicence = "MIT-CMU"\nreason = "r"\nevidence = "https://e"\n'
        'accepted-by = "a"\naccepted-on = 2026-12-08\n'
        "[[exception]]\n"
        'package = "x==1"\nlicence = "MIT"\nreason = "r"\nevidence = "http://e"\n'
        'accepted-by = "a"\naccepted-on = 2026-12-08\n'
        "[[exception]]\n"
        'package = "y==1"\nlicence = "MIT"\n',
        encoding="utf-8",
    )
    found, errors = check_licenses.load_exceptions(path)
    assert list(found) == ["pyphen==0.19.0"]
    assert found["pyphen==0.19.0"].accepted_on == "2026-12-08"
    assert errors == [
        "licence-exceptions.toml: exception 2: package must be name==version, got 'pillow'",
        "licence-exceptions.toml: exception 3: evidence must link that version's LICENSE (https://)",
        "licence-exceptions.toml: exception 4 lacks reason, evidence, accepted-by, accepted-on (ADR-0024)",
    ]


def test_a_duplicate_a_non_array_and_an_invalid_file_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "licence-exceptions.toml"
    entry = (
        '[[exception]]\npackage = "x==1"\nlicence = "MIT"\nreason = "r"\nevidence = "https://e"\n'
        'accepted-by = "a"\naccepted-on = 2026-12-08\n'
    )
    path.write_text(entry + entry, encoding="utf-8")
    found, errors = check_licenses.load_exceptions(path)
    assert list(found) == ["x==1"]
    assert errors == ["licence-exceptions.toml: x==1 is listed twice"]
    path.write_text('exception = "none"\n', encoding="utf-8")
    assert check_licenses.load_exceptions(path) == (
        {},
        ["licence-exceptions.toml: 'exception' must be an array of tables ([[exception]])"],
    )
    path.write_text("[[exception]\n", encoding="utf-8")
    found, errors = check_licenses.load_exceptions(path)
    assert found == {}
    assert len(errors) == 1
    assert errors[0].startswith("licence-exceptions.toml: not valid TOML")


def test_an_exception_holds_for_a_package_without_licence_metadata() -> None:
    dists = [FakeDistribution("bare", "1.0", None)]
    exceptions = {"bare==1.0": exception("bare==1.0", "MIT")}
    assert check_licenses.problems(dists, {"bare"}, exceptions) == []  # type: ignore[arg-type]


def test_the_exceptions_file_is_valid() -> None:
    """The product's own `licence-exceptions.toml` (core's template in a new product)."""
    assert check_licenses.load_exceptions()[1] == []
