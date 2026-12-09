#!/usr/bin/env python3
"""Document ID checks (ai-factory-core ADR-0007).

- ADR files are named ADR-NNNN-kebab.md, numbers are unique, frontmatter has a status.
- `refines`, `supersedes` and `superseded-by` name existing ADRs. `superseded-by` is matched
  by the other ADR's `supersedes`; a `superseded` ADR names its successor; an accepted ADR's
  `supersedes` targets are `superseded` by it. An ADR does not refine itself (#354).
- docs/adr/README.md lists every ADR exactly once, with the status from its file, and its
  "Refined by" column lists the ADRs whose `refines` name the row, exactly as `ADR-0002, ADR-0005`
  (ascending, comma and space) or `–` when none.
  An index without the column passes while no ADR has `refines` (#354).
- Requirement IDs (FR-NN, NFR-NN) in docs/requirements/requirements.md are unique, their
  status is `proposed`, `accepted`, `implemented`, `verified`, `deprecated` or
  `deprecated (→ ID)`, and the target of a deprecation has a row (#354).
- Change request IDs (CR-NNN) in docs/requirements/changes.md are unique; every CR-NNN
  cited in the register, docs/roadmap.md or docs/ux/acceptance/*.md has a row there;
  every FR/NFR named in a change request's Requirements column is in the register
  (ai-factory-core ADR-0028). Other files (ADRs, specs, skills) may use CR IDs as examples.
- Every FR, NFR, ADR and CR ID in the `## Sources` table of specs/*/spec.md exists (FR-06,
  ADR-0027, #354); spec-local IDs (`FR-001`) and IDs prefixed `core ` or `vault:` are skipped.
  The rest of a spec is not checked.

Exit code 0 = ok, 1 = problems found. Standard library only.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

ADR_DIR = Path("docs/adr")
ADR_INDEX = ADR_DIR / "README.md"
REQUIREMENTS = Path("docs/requirements/requirements.md")
CHANGES = Path("docs/requirements/changes.md")
CITING = (REQUIREMENTS, Path("docs/roadmap.md"))
ACCEPTANCE_DIR = Path("docs/ux/acceptance")
ADR_NAME = re.compile(r"^ADR-(\d{4})-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
INDEX_ROW = re.compile(r"^\|\s*\[ADR-(\d{4})\]\(([^)]+)\)\s*\|[^|]*\|\s*([^|]+?)\s*\|(?:\s*([^|]*?)\s*\|)?\s*$")
INDEX_HEAD = re.compile(r"^\|\s*ADR\s*\|\s*Title\s*\|\s*Status\s*\|(\s*Refined by\s*\|)?\s*$")
ADR_ID = re.compile(r"ADR-(\d{4})")
NONE = ("–", "-", "")
REQ_STATUS = re.compile(r"^(?:proposed|accepted|implemented|verified|deprecated(?: \(→ ((?:FR|NFR)-\d{2,})\))?)$")
SPECS = Path("specs")
SOURCE_ID = re.compile(r"(?<![\w:/-])((?:FR|NFR|ADR|CR)-(\d+))\b")
PREFIXED = ("core ",)  # `vault:ADR-…` is excluded by the lookbehind of SOURCE_ID
REQ_ROW = re.compile(r"^\|\s*((?:FR|NFR)-\d{2,})\s*\|")
CR_ROW = re.compile(r"^\|\s*(CR-\d{3,})\s*\|")
CR_REF = re.compile(r"\bCR-\d{3,}\b")
REQ_REF = re.compile(r"\b(?:FR|NFR)-\d{2,}\b")


def frontmatter(text: str) -> dict[str, str]:
    """The `key: value` pairs between the first two `---` lines; empty without frontmatter."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fields: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return fields
        key, sep, value = line.partition(":")
        if sep and key.strip() and not key.startswith((" ", "\t")):
            fields[key.strip()] = value.strip()
    return {}


def adr_refs(value: str) -> tuple[list[str], list[str]]:
    """ADR numbers named in a frontmatter field, and the tokens that are not ADR IDs."""
    numbers: list[str] = []
    bad: list[str] = []
    for token in re.split(r"[,\s]+", value.strip()):
        if not token:
            continue
        match = ADR_ID.fullmatch(token)
        if match:
            numbers.append(match.group(1))
        else:
            bad.append(token)
    return numbers, bad


def adr_ids(root: Path) -> set[str]:
    """`ADR-NNNN` of every well-named ADR file."""
    return {f"ADR-{m.group(1)}" for p in (root / ADR_DIR).glob("ADR-*.md") if (m := ADR_NAME.match(p.name))}


def check_adrs(root: Path) -> list[str]:
    errors: list[str] = []
    adr_dir = root / ADR_DIR
    files = sorted(p for p in adr_dir.glob("ADR-*.md"))
    numbers: dict[str, Path] = {}
    statuses: dict[str, str] = {}
    links: dict[str, dict[str, list[str]]] = {}
    for path in files:
        match = ADR_NAME.match(path.name)
        if not match:
            errors.append(f"bad ADR file name: {path.name} (expected ADR-NNNN-kebab.md)")
            continue
        number = match.group(1)
        if number in numbers:
            errors.append(f"duplicate ADR number {number}: {numbers[number].name}, {path.name}")
        numbers[number] = path
        fields = frontmatter(path.read_text(encoding="utf-8"))
        if not fields.get("status"):
            errors.append(f"{path.name}: missing status in frontmatter")
        else:
            statuses[number] = fields["status"]
        links[number] = {}
        for field in ("refines", "supersedes", "superseded-by"):
            refs, bad = adr_refs(fields.get(field, ""))
            links[number][field] = refs
            errors += [f"ADR-{number}: bad value {token!r} in {field} (expected ADR-NNNN)" for token in bad]

    refined_by: dict[str, list[str]] = {n: [] for n in numbers}
    for number, fields in sorted(links.items()):
        for field, refs in fields.items():
            errors += [f"ADR-{number}: {field} names ADR-{ref}, which does not exist"
                       for ref in refs if ref not in numbers]
        for ref in fields["refines"]:
            if ref == number:
                errors.append(f"ADR-{number}: refines itself")
            elif ref in refined_by and number not in refined_by[ref]:
                refined_by[ref].append(number)
        for ref in fields["superseded-by"]:
            if ref in links and number not in links[ref]["supersedes"]:
                errors.append(f"ADR-{number} is superseded-by ADR-{ref}, but ADR-{ref} does not name it in supersedes")
        if statuses.get(number) == "superseded" and not fields["superseded-by"]:
            errors.append(f"ADR-{number} is superseded, but its superseded-by is empty")
        if statuses.get(number) == "accepted":
            for ref in fields["supersedes"]:
                if ref in links and (statuses.get(ref) != "superseded" or number not in links[ref]["superseded-by"]):
                    errors.append(f"accepted ADR-{number} supersedes ADR-{ref}, but ADR-{ref} is not "
                                  f"'superseded' with superseded-by ADR-{number}")
    expected = {n: ", ".join(f"ADR-{r}" for r in sorted(refs)) or "–" for n, refs in refined_by.items()}

    index_path = root / ADR_INDEX
    if not index_path.is_file():
        return errors + [f"missing {ADR_INDEX}"]
    listed: Counter[str] = Counter()
    lines = index_path.read_text(encoding="utf-8").splitlines()
    has_column = any((head := INDEX_HEAD.match(line)) and head.group(1) for line in lines)
    refining = sorted({r for refs in refined_by.values() for r in refs})
    if refining and not has_column:
        errors.append(f"{ADR_INDEX} has no 'Refined by' column, but "
                      f"{', '.join(f'ADR-{r}' for r in refining)} refine other ADRs")
    for line in lines:
        row = INDEX_ROW.match(line)
        if not row:
            continue
        number, link, status, cell = row.groups()
        listed[number] += 1
        if number not in numbers:
            errors.append(f"index lists ADR-{number}, but no such file exists")
            continue
        if link != numbers[number].name:
            errors.append(f"index link for ADR-{number} is {link}, file is {numbers[number].name}")
        if number in statuses and status != statuses[number]:
            errors.append(f"index status for ADR-{number} is {status!r}, file says {statuses[number]!r}")
        if has_column:
            actual = "–" if cell in NONE else cell
            if actual != expected[number]:
                errors.append(f"index 'Refined by' for ADR-{number} is {(cell or '')!r}, expected {expected[number]!r}")
    errors += [f"ADR-{n} listed {c} times in index" for n, c in listed.items() if c > 1]
    errors += [f"ADR-{n} missing from index" for n in numbers if n not in listed]
    return errors


def register_rows(root: Path) -> list[tuple[int, str, str]]:
    """(line number, ID, status) of every FR and NFR row of the register, in register order; none
    without the register.

    The one parser of the register's rows (#338): CI `Roadmap` and the router
    (`scripts/factory_status.py`) read them through `check_roadmap.requirement_rows`, which calls it.
    """
    path = root / REQUIREMENTS
    rows: list[tuple[int, str, str]] = []
    if not path.is_file():
        return rows
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if match := REQ_ROW.match(line):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            rows.append((number, match.group(1), cells[-1]))
    return rows


def check_requirements(root: Path) -> list[str]:
    path = root / REQUIREMENTS
    if not path.is_file():
        return [f"missing {REQUIREMENTS}"]
    rows = register_rows(root)
    ids = [req for _, req, _ in rows]
    errors = [f"duplicate requirement ID {i}" for i, c in Counter(ids).items() if c > 1]
    for line, req, status in rows:
        match = REQ_STATUS.match(status)
        if not match:
            errors.append(f"{REQUIREMENTS}:{line} {req} has status {status!r} (expected proposed, accepted, "
                          "implemented, verified, deprecated or deprecated (→ ID))")
        elif match.group(1) and match.group(1) not in ids:
            errors.append(f"{REQUIREMENTS}:{line} {req} is deprecated in favour of {match.group(1)}, which has no row")
    return errors


def requirement_ids(root: Path) -> set[str]:
    return {req for _, req, _ in register_rows(root)}


def change_request_ids(root: Path) -> set[str]:
    path = root / CHANGES
    if not path.is_file():
        return set()
    return {m.group(1) for line in path.read_text(encoding="utf-8").splitlines() if (m := CR_ROW.match(line))}


def check_specs(root: Path) -> list[str]:
    """IDs in the `## Sources` table of every spec must exist (FR-06, #354)."""
    specs = sorted((root / SPECS).glob("*/spec.md")) if (root / SPECS).is_dir() else []
    if not specs:
        return []
    known = requirement_ids(root) | change_request_ids(root) | adr_ids(root)
    errors: list[str] = []
    for spec in specs:
        rel = spec.relative_to(root).as_posix()
        in_sources = False
        for number, line in enumerate(spec.read_text(encoding="utf-8").splitlines(), start=1):
            if line.startswith("## "):
                in_sources = line.startswith("## Sources")
                continue
            if not in_sources or not line.lstrip().startswith("|"):
                continue
            for match in SOURCE_ID.finditer(line):
                ident, digits = match.groups()
                if ident.startswith(("FR-", "NFR-")) and len(digits) >= 3 and digits.startswith("0"):
                    continue  # spec-local (FR-001)
                if line[:match.start()].endswith(PREFIXED):
                    continue  # another repository (core ADR-0044, vault:ADR-0003)
                if ident not in known:
                    errors.append(f"{rel}:{number} cites {ident} in Sources, which does not exist")
    return errors


def check_changes(root: Path) -> list[str]:
    errors: list[str] = []
    path = root / CHANGES
    rows: dict[str, list[str]] = {}
    ids: list[str] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if match := CR_ROW.match(line):
                ids.append(match.group(1))
                rows[match.group(1)] = [cell.strip() for cell in line.strip().strip("|").split("|")]
    errors += [f"duplicate change request ID {i}" for i, c in Counter(ids).items() if c > 1]

    known = requirement_ids(root)
    for cr, cells in rows.items():
        named = cells[3] if len(cells) > 3 else ""
        errors += [f"{cr} names {req}, which is not in {REQUIREMENTS}"
                   for req in dict.fromkeys(REQ_REF.findall(named)) if req not in known]

    citing = [root / p for p in CITING]
    if (root / ACCEPTANCE_DIR).is_dir():
        citing += sorted((root / ACCEPTANCE_DIR).glob("*.md"))
    missing = "" if path.is_file() else " (file missing)"
    for file in citing:
        if not file.is_file():
            continue
        rel = file.relative_to(root).as_posix()
        for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), start=1):
            for cr in dict.fromkeys(CR_REF.findall(line)):
                if cr not in rows:
                    errors.append(f"{rel}:{number} cites {cr}, which is not in {CHANGES}{missing}")
    return errors


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    failed = False
    for name, check in (("adr", check_adrs), ("requirements", check_requirements),
                        ("changes", check_changes), ("specs", check_specs)):
        errors = check(root)
        print(f"[{'FAIL' if errors else 'ok'}] {name}")
        for error in errors:
            print(f"  - {error}")
        failed |= bool(errors)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
