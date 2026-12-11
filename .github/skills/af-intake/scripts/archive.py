#!/usr/bin/env python3
"""Archive one source material in docs/sources/ (skill af-intake; core ADR-0023).

Run from the product repository root:
  python3 <skill>/scripts/archive.py --file <path> --title <title> --lang pl|en|mixed
                                     [--slug <slug>] [--new-version-of SRC-NN] [--received YYYY-MM-DD]

Picks the next free SRC-NN (or the next vN of --new-version-of, marking its current
row superseded), copies the file byte for byte to SRC-NN-<slug>/vN/original.<ext>,
computes SHA-256, appends the register row, deletes the file when it was dropped in
docs/sources/incoming/ (so the router's gate incoming-sources opens) and prints the result
as JSON. Refuses a file whose SHA-256 is already in the register. Writes nothing when it
refuses. Exit code 0 = archived, 1 = refused. Standard library only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

SOURCES = Path("docs/sources")
REGISTER = SOURCES / "README.md"
INCOMING = SOURCES / "incoming"
ROW = re.compile(r"^\| (SRC-(\d{2,})) \| v(\d+) \| ([^|]*) \| (SRC-\d{2,}-[a-z0-9-]+)/v\d+/[^|]+ \| [^|]* \| ([^|]*) \|")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def slugify(title: str) -> str:
    ascii_title = title.lower().translate(str.maketrans("ąćęłńóśźż", "acelnoszz"))
    return "-".join(re.findall(r"[a-z0-9]+", ascii_title))[:40].strip("-") or "source"


def refuse(message: str) -> int:
    print(json.dumps({"ok": False, "error": message}))
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--lang", choices=["pl", "en", "mixed"], required=True)
    parser.add_argument("--slug")
    parser.add_argument("--new-version-of", metavar="SRC-NN")
    parser.add_argument("--received", default=dt.date.today().isoformat())
    args = parser.parse_args(argv)

    root = Path.cwd()
    register = root / REGISTER
    if not register.is_file():
        return refuse(f"{REGISTER} is missing: run from the root of a product made by factory init")
    source = args.file.resolve()
    if not source.is_file():
        return refuse(f"{args.file}: no such file")
    dropped = False  # in incoming/: deleted once archived
    try:
        inside = source.relative_to((root / SOURCES).resolve())
        if inside.parts[0] != INCOMING.name:
            return refuse(f"{args.file} is already under {SOURCES}; only incoming/ may be archived")
        dropped = True
    except ValueError:
        pass
    if "|" in args.title:
        return refuse("the title must not contain '|'")

    lines = register.read_text(encoding="utf-8").splitlines()
    rows = [(i, m) for i, line in enumerate(lines) if (m := ROW.match(line))]
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    for _, m in rows:
        if m.group(6).strip() == digest:
            return refuse(f"{args.file} is already archived as {m.group(1)}@v{m.group(3)} (same SHA-256)")
    if args.new_version_of:
        mine = [(i, m) for i, m in rows if m.group(1) == args.new_version_of]
        if not mine:
            return refuse(f"{args.new_version_of} is not in the register")
        source_id = args.new_version_of
        directory = mine[0][1].group(5)
        version = max(int(m.group(3)) for _, m in mine) + 1
        supersedes = f"{source_id}@v{version - 1}"
    else:
        slug = args.slug or slugify(args.title)
        if not SLUG.fullmatch(slug):
            return refuse(f"slug {slug!r}: lower-case letters, digits and hyphens")
        number = max((int(m.group(2)) for _, m in rows), default=0) + 1
        source_id = f"SRC-{number:02d}"
        directory = f"{source_id}-{slug}"
        version = 1
        supersedes = "–"

    suffix = source.suffix.lower() or ".bin"
    rel = f"{directory}/v{version}/original{suffix}"
    target = root / SOURCES / rel
    if target.parent.exists():
        return refuse(f"{SOURCES}/{directory}/v{version} already exists")

    target.parent.mkdir(parents=True)
    shutil.copyfile(source, target)
    if args.new_version_of:
        for i, m in rows:
            if m.group(1) == source_id:
                cells = lines[i].split(" | ")
                if cells[6] == "current":
                    cells[6] = "superseded"
                    lines[i] = " | ".join(cells)
    lines.append(
        f"| {source_id} | v{version} | {args.title} | {rel} | {args.lang} | {digest} | current | {supersedes} | {args.received} |"
    )
    register.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if dropped:
        source.unlink()
    print(json.dumps({
        "ok": True, "id": source_id, "version": f"v{version}", "citation": f"{source_id}@v{version}",
        "directory": f"{SOURCES}/{directory}/v{version}", "original": f"{SOURCES}/{rel}", "sha256": digest,
        "supersedes": None if supersedes == "–" else supersedes,
        "removed": (INCOMING / inside.relative_to(INCOMING.name)).as_posix() if dropped else None,
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
