"""Licence gate (ai-factory-core ADR-0024): every installed package carries an allowed licence.

Managed by ai-factory-core (product sync refreshes it, core spec 330); do not edit here.
Runtime dependencies (the closure of `[project] dependencies`) only permissive licences;
development tools may also be MPL-2.0, MPL-1.1, CC-BY-4.0 or Python-2.0. A missing or any
other licence fails. Exceptions are reviewed by hand and listed in the product's own
`licence-exceptions.toml` (next to `pyproject.toml`; missing means none) per `name==version`,
so an upgrade is reviewed again. Each one names the licence chosen, which must be one side of
the package's own licence expression, the reason, the evidence (that version's LICENSE) and
who accepted it on which date. Legal approval stays with each organisation's policy.

Usage: uv run python -m scripts.check_licenses   (exit 0 = ok, 1 = a licence is not allowed)
"""

from __future__ import annotations

import re
import sys
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

PERMISSIVE = {
    "MIT",
    "MIT-0",
    "MIT-CMU",  # HPND family, OSI-approved, notice only (Pillow; core #319)
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "ISC",
    "0BSD",
    "CC0-1.0",
    "BlueOak-1.0.0",
    "Unlicense",
    "PSF-2.0",
}
DEV_ONLY = {"MPL-2.0", "MPL-1.1", "CC-BY-4.0", "Python-2.0"}
# Trove classifiers and free-text licence fields of older metadata, mapped to SPDX.
CLASSIFIERS = {
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
    "License :: OSI Approved :: BSD License": "BSD-3-Clause",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "License :: OSI Approved :: The Unlicense (Unlicense)": "Unlicense",
}
TEXT = {
    "mit": "MIT",
    "mit license": "MIT",
    "the mit license": "MIT",
    "apache 2.0": "Apache-2.0",
    "apache-2.0": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "apache software license": "Apache-2.0",
    "bsd": "BSD-3-Clause",
    "bsd license": "BSD-3-Clause",
    "bsd-3-clause": "BSD-3-Clause",
    "bsd 3-clause license": "BSD-3-Clause",
    "bsd 2-clause license": "BSD-2-Clause",
    "bsd-2-clause": "BSD-2-Clause",
    "3-clause bsd license": "BSD-3-Clause",
    "new bsd license": "BSD-3-Clause",
    "isc": "ISC",
    "isc license": "ISC",
    "mpl-2.0": "MPL-2.0",
    "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0",
    "mit-cmu": "MIT-CMU",
    "psf-2.0": "PSF-2.0",
}
EXCEPTION_FIELDS = ("package", "licence", "reason", "evidence", "accepted-by", "accepted-on")


API = Path(__file__).resolve().parents[1]
EXCEPTIONS_FILE = API / "licence-exceptions.toml"


@dataclass(frozen=True)
class LicenceException:
    """One hand-reviewed exception of `licence-exceptions.toml` (ADR-0024, core spec 330)."""

    package: str  # name==version
    licence: str  # the SPDX licence chosen: one side of the package's own expression
    reason: str
    evidence: str  # URL of that version's LICENSE
    accepted_by: str
    accepted_on: str  # ISO date


def load_exceptions(path: Path = EXCEPTIONS_FILE) -> tuple[dict[str, LicenceException], list[str]]:
    """The exceptions by `name==version`, and one message per malformed entry; no file = none."""
    if not path.is_file():
        return {}, []
    try:
        with path.open("rb") as handle:
            entries = tomllib.load(handle).get("exception", [])
    except tomllib.TOMLDecodeError as exc:
        return {}, [f"{path.name}: not valid TOML ({exc})"]
    if not isinstance(entries, list):
        return {}, [f"{path.name}: 'exception' must be an array of tables ([[exception]])"]
    found: dict[str, LicenceException] = {}
    errors: list[str] = []
    for number, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            errors.append(f"{path.name}: exception {number} is not a table")
            continue
        missing = [key for key in EXCEPTION_FIELDS if not str(entry.get(key, "")).strip()]
        if missing:
            errors.append(f"{path.name}: exception {number} lacks {', '.join(missing)} (ADR-0024)")
            continue
        values = {key: str(entry[key]).strip() for key in EXCEPTION_FIELDS}
        if not re.fullmatch(r"[^=\s]+==[^=\s]+", values["package"]):
            errors.append(
                f"{path.name}: exception {number}: package must be name==version, got {values['package']!r}"
            )
            continue
        if not values["evidence"].startswith("https://"):
            errors.append(
                f"{path.name}: exception {number}: evidence must link that version's LICENSE (https://)"
            )
            continue
        key = values["package"]
        if key in found:
            errors.append(f"{path.name}: {key} is listed twice")
            continue
        found[key] = LicenceException(
            values["package"],
            values["licence"],
            values["reason"],
            values["evidence"],
            values["accepted-by"],
            values["accepted-on"],
        )
    return found, errors


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_name(requirement: str) -> str:
    return canonical(re.split(r"[\s;<>=!~\[(]", requirement, maxsplit=1)[0])


def runtime_closure() -> set[str]:
    with (API / "pyproject.toml").open("rb") as handle:
        roots = tomllib.load(handle)["project"]["dependencies"]
    seen: set[str] = set()
    todo = [requirement_name(r) for r in roots]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        try:
            requires = metadata.requires(name) or []
        except metadata.PackageNotFoundError:
            continue
        todo.extend(requirement_name(r) for r in requires if "extra ==" not in r)
    return seen


def licence_of(dist: metadata.Distribution) -> str | None:
    meta = dist.metadata
    if expression := meta.get("License-Expression"):
        return str(expression)
    text = (meta.get("License") or "").strip()
    if text and "\n" not in text and text.lower() in TEXT:
        return TEXT[text.lower()]
    found = sorted({CLASSIFIERS[c] for c in meta.get_all("Classifier") or [] if c in CLASSIFIERS})
    return " OR ".join(found) if found else None


def allowed(expression: str, dev: bool) -> bool:
    """SPDX: `A OR B` passes when one side passes; `A AND B` needs both."""
    text = expression.replace("(", " ").replace(")", " ").strip()
    if re.search(r"\sAND\s", text):
        return all(allowed(part, dev) for part in re.split(r"\s+AND\s+", text))
    return any(item in PERMISSIVE or (dev and item in DEV_ONLY) for item in re.split(r"\s+OR\s+", text))


def sides(expression: str) -> set[str]:
    """Every licence an SPDX expression names (`(A OR B) AND C` → {A, B, C})."""
    text = expression.replace("(", " ").replace(")", " ")
    return {item for item in re.split(r"\s+(?:OR|AND|WITH)\s+|\s+", text.strip()) if item}


def problems(
    distributions: Iterable[metadata.Distribution],
    runtime: set[str],
    exceptions: Mapping[str, LicenceException] | None = None,
) -> list[str]:
    """One message per installed package whose licence is missing or not allowed."""
    exceptions = exceptions or {}
    found = []
    for dist in sorted(distributions, key=lambda d: canonical(d.name)):
        name = canonical(dist.name)
        if name == "api":
            continue
        dev = name not in runtime
        expression = licence_of(dist)
        role = "development" if dev else "runtime"
        package = f"{dist.name}=={dist.version}"
        if (exception := exceptions.get(package)) is not None:
            if expression is not None and exception.licence not in sides(expression):
                found.append(
                    f"{package} ({role}): the exception chooses {exception.licence!r}, which is not a side "
                    f"of its licence {expression!r}; review it again ({EXCEPTIONS_FILE.name})"
                )
            continue
        if expression is None:
            found.append(
                f"{package} ({role}): no licence in its metadata; review it and add it to "
                f"{EXCEPTIONS_FILE.name}"
            )
        elif not allowed(expression, dev):
            found.append(f"{package} ({role}): licence {expression!r} is not allowed (ADR-0024)")
    return found


def main() -> int:
    runtime = runtime_closure()
    exceptions, found = load_exceptions()
    found += problems(metadata.distributions(), runtime, exceptions)
    for problem in found:
        print(f"error: {problem}", file=sys.stderr)
    if not found:
        print(f"licences: ok ({len(runtime)} runtime packages)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
