#!/usr/bin/env python3
"""Check source materials against their register (CI `Sources`, FR-12, ADR-0023).

The register `docs/sources/README.md` has one row per version:
  | ID | Version | Title | File | Lang | SHA-256 | Status | Supersedes | Received |
and each version lives in `docs/sources/SRC-NN-<slug>/vN/` with exactly one
`original.<ext>` (the bytes as received) and an optional `content.md`.

Errors:
1. a row is malformed (ID, version, file path, lang, hash, status, supersedes,
   date), an (ID, version) pair repeats, an ID has two slugs or more than one
   `current` row;
2. a version directory does not hold exactly its one original, or the original's
   SHA-256 differs from the row;
3. a file under `docs/sources/` is not registered (`README.md`, `incoming/`, the
   originals and their `content.md` are);
4. a `SRC-NN@vN` cited in Markdown under `docs/` or `specs/` has no row;
5. a file under `docs/sources/` (outside `incoming/`) exceeds the size limit;
6. `Supersedes` names no row of the same ID.

Without `docs/sources/` (core) the check passes. Exit code 0 = ok, 1 = errors.
Standard library only; products run it with plain python3.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

SOURCES = Path("docs/sources")
REGISTER = SOURCES / "README.md"
INCOMING = "incoming"
MAX_BYTES = 25 * 1024 * 1024
COLUMNS = ("ID", "Version", "Title", "File", "Lang", "SHA-256", "Status", "Supersedes", "Received")
ID = re.compile(r"SRC-\d{2,}")
VERSION = re.compile(r"v[1-9]\d*")
FILE = re.compile(r"(SRC-\d{2,})-([a-z0-9]+(?:-[a-z0-9]+)*)/(v[1-9]\d*)/original\.[A-Za-z0-9]+")
LANGS = ("pl", "en", "mixed")
STATUSES = ("current", "superseded", "withdrawn")
SHA = re.compile(r"[0-9a-f]{64}")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
NONE = ("–", "-", "")
CITATION = re.compile(r"\b(SRC-\d{2,})@(v[1-9]\d*)\b")


@dataclass(frozen=True)
class Row:
    line: int
    id: str
    version: str
    title: str
    file: str
    lang: str
    sha: str
    status: str
    supersedes: str
    received: str

    @property
    def key(self) -> str:
        return f"{self.id}@{self.version}"


def parse_register(text: str) -> tuple[list[Row], list[str]]:
    rows: list[Row] = []
    errors: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.startswith("| SRC-"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != len(COLUMNS):
            errors.append(f"{REGISTER}:{number}: expected {len(COLUMNS)} columns ({' | '.join(COLUMNS)})")
            continue
        rows.append(Row(number, *cells))
    return rows, errors


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_rows(rows: list[Row]) -> list[str]:
    errors: list[str] = []
    for row in rows:
        where = f"{REGISTER}:{row.line} {row.key}"
        if not ID.fullmatch(row.id):
            errors.append(f"{where}: ID must be SRC-NN")
        if not VERSION.fullmatch(row.version):
            errors.append(f"{where}: version must be vN")
        match = FILE.fullmatch(row.file)
        if not match or match.group(1) != row.id or match.group(3) != row.version:
            errors.append(f"{where}: file must be {row.id}-<slug>/{row.version}/original.<ext>, got {row.file!r}")
        if row.lang not in LANGS:
            errors.append(f"{where}: lang must be one of {', '.join(LANGS)}")
        if not SHA.fullmatch(row.sha):
            errors.append(f"{where}: SHA-256 must be 64 lower-case hex digits")
        if row.status not in STATUSES:
            errors.append(f"{where}: status must be one of {', '.join(STATUSES)}")
        if row.supersedes not in NONE and not CITATION.fullmatch(row.supersedes):
            errors.append(f"{where}: supersedes must be – or SRC-NN@vN")
        if not DATE.fullmatch(row.received):
            errors.append(f"{where}: received must be YYYY-MM-DD")
    errors += [f"{REGISTER}: {key} has {n} rows" for key, n in Counter(r.key for r in rows).items() if n > 1]
    slugs: dict[str, set[str]] = {}
    for row in rows:
        slugs.setdefault(row.id, set()).add(row.file.split("/", 1)[0])
    errors += [f"{REGISTER}: {i} uses several directories: {', '.join(sorted(s))}" for i, s in slugs.items() if len(s) > 1]
    current = Counter(r.id for r in rows if r.status == "current")
    errors += [f"{REGISTER}: {i} has {n} current rows" for i, n in current.items() if n > 1]
    keys = {r.key for r in rows}
    for row in rows:
        if row.supersedes in NONE:
            continue
        if row.supersedes not in keys or row.supersedes.split("@")[0] != row.id:
            errors.append(f"{REGISTER}:{row.line} {row.key}: supersedes {row.supersedes}, which is not a row of {row.id}")
    return errors


def check_files(root: Path, rows: list[Row], max_bytes: int) -> list[str]:
    errors: list[str] = []
    base = root / SOURCES
    registered = {f"{SOURCES}/README.md"}
    for row in rows:
        original = base / row.file
        directory = original.parent
        registered |= {f"{SOURCES}/{row.file}", f"{SOURCES}/{Path(row.file).parent.as_posix()}/content.md"}
        originals = sorted(p.name for p in directory.glob("original.*")) if directory.is_dir() else []
        if originals != [original.name]:
            errors.append(f"{SOURCES}/{Path(row.file).parent.as_posix()}: expected exactly {original.name}, found {originals or 'none'}")
            continue
        if SHA.fullmatch(row.sha) and sha256(original) != row.sha:
            errors.append(f"{SOURCES}/{row.file}: SHA-256 differs from the register ({row.key})")
    for path in sorted(base.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if not path.is_file() or path.relative_to(base).parts[0] == INCOMING:
            continue
        if rel not in registered:
            errors.append(f"{rel}: not in the register (add sources with the af-intake skill)")
        size = path.stat().st_size
        if size > max_bytes:
            errors.append(f"{rel}: {size} bytes, over the limit of {max_bytes}")
    return errors


def check_citations(root: Path, rows: list[Row]) -> list[str]:
    keys = {r.key for r in rows}
    errors: list[str] = []
    for top in ("docs", "specs"):
        for path in sorted((root / top).rglob("*.md")):
            rel = path.relative_to(root)
            if rel.parts[:2] == SOURCES.parts and len(rel.parts) > 3:
                continue  # the evidence itself is not checked for citations
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
                for match in CITATION.finditer(line):
                    key = f"{match.group(1)}@{match.group(2)}"
                    if key not in keys:
                        errors.append(f"{rel.as_posix()}:{number}: cites {key}, which is not in {REGISTER}")
    return errors


def check(root: Path, max_bytes: int = MAX_BYTES) -> list[str] | None:
    """Errors, or None when the repository has no source materials."""
    register = root / REGISTER
    if not (root / SOURCES).is_dir():
        return None
    if not register.is_file():
        return [f"missing {REGISTER}"]
    rows, errors = parse_register(register.read_text(encoding="utf-8"))
    errors += check_rows(rows)
    errors += check_files(root, rows, max_bytes)
    errors += check_citations(root, rows)
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", nargs="?", type=Path, default=Path("."), help="repository root (default: .)")
    parser.add_argument("--max-bytes", type=int, default=MAX_BYTES, help="size limit per file (default: 25 MB)")
    args = parser.parse_args(argv)
    errors = check(args.root, args.max_bytes)
    if errors is None:
        print("[ok] Sources: none")
        return 0
    print(f"[{'FAIL' if errors else 'ok'}] Sources")
    for error in errors:
        print(f"  - {error}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
