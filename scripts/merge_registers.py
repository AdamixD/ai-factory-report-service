#!/usr/bin/env python3
"""merge_registers – a git merge driver that merges Markdown register tables by row ID (core #360, core ADR-0073).

Usage (git runs it through `merge.register.driver`, see .gitattributes):
    python3 scripts/merge_registers.py %O %A %B %P

%O is the merge base, %A the current side (written with the result), %B the other side, %P the
path shown in messages. The shared registers (`docs/requirements/requirements.md`,
`docs/requirements/changes.md`, `docs/adr/README.md`, `docs/roadmap.md`) are prose with tables
whose first column holds an ID. Union merge kept stale rows and doubled tables, and the roadmap
conflicted on every parallel pull request, so this driver merges them in two parts:

- the text outside the keyed tables, table headers included, is a three-way text merge
  (`git merge-file`); a conflict there keeps git's markers;
- the rows of every keyed table are merged by ID, three-way: a row changed on one side takes that
  side, a row changed on both sides is merged cell by cell, a row moved to another table of the
  file follows the side that moved it; when one side appended columns to a table, the old
  columns of a row merge and the new ones come from that side. The same cell changed
  differently, a change against a deletion, or a new or changed row whose cell count differs
  from its table's header after the header's column count changed (a row in the old layout) is
  a conflict: markers around that row only and a message naming the ID. A new ID added on both
  sides with different rows keeps both rows (an ID collision; CI `Document IDs` reports it,
  core NFR-05).

A table is keyed when every row's first cell (a link's text for `[ADR-NNNN](…)`) is an ID such as
`FR-NN`, `NFR-NN`, `CR-NNN`, `ADR-NNNN`, `vault:ADR-NNNN`, `E<n>`, `US-NN` or `T-NN`, and no ID repeats in it;
any other table is merged as text. A file whose keyed tables cannot be matched across the three
versions (a duplicate ID across tables, a renamed heading above a table with changed rows) falls
back to a plain three-way text merge. Rows new on one side keep that side's order: after the
other side's new rows when appended, after their preceding common row otherwise.

Exit 0 when merged cleanly, 1 with conflicts (git then marks the path unmerged), 2 on a usage or
read error. Standard library only; needs `git` on PATH for the text merge.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field

ID_RE = re.compile(r"^(?:vault:)?[A-Z]{1,5}-?\d+[a-z]?$")
LINK_RE = re.compile(r"^\[([^\]]+)\]\([^)]*\)$")
SEPARATOR_RE = re.compile(r"^\|(\s*:?-{3,}:?\s*\|)+\s*$")
CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
PLACEHOLDER_PREFIX = "<!-- merge-registers table "
PLACEHOLDER = PLACEHOLDER_PREFIX + "{} -->"
MARKER = 7


class Fallback(Exception):
    """The file cannot be merged by ID; merge it as text."""


@dataclass
class Version:
    skeleton: list[str] = field(default_factory=list)
    rows: dict[str, tuple[str, str]] = field(default_factory=dict)  # id -> (table, line)
    order: dict[str, list[str]] = field(default_factory=dict)  # table -> ids in order
    headers: dict[str, str] = field(default_factory=dict)  # table -> header line


def cells(line: str) -> list[str]:
    parts = CELL_SPLIT_RE.split(line.strip())
    if parts and parts[0] == "":
        parts = parts[1:]
    if parts and parts[-1] == "":
        parts = parts[:-1]
    return parts


def row_id(line: str) -> str | None:
    parts = cells(line)
    if not parts:
        return None
    first = parts[0].strip()
    link = LINK_RE.match(first)
    if link:
        first = link.group(1).strip()
    return first if ID_RE.match(first) else None


def parse(text: str) -> Version:
    """Split a file into its skeleton (keyed table rows replaced by a placeholder) and rows."""
    lines = text.split("\n")
    version = Version()
    heading, count, i = "", {}, 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("#"):
            heading = line.strip()
        is_table = (line.startswith("|") and i + 1 < len(lines)
                    and SEPARATOR_RE.match(lines[i + 1].rstrip()) is not None)
        if not is_table:
            version.skeleton.append(line)
            i += 1
            continue
        j = i + 2
        while j < len(lines) and lines[j].startswith("|"):
            j += 1
        body = lines[i + 2:j]
        ids = [row_id(row) for row in body]
        keyed = all(ids) and len(set(ids)) == len(ids)
        version.skeleton.extend(lines[i:i + 2])
        if keyed:
            number = count.get(heading, 0)
            count[heading] = number + 1
            table = f"{heading}#{number}"
            version.skeleton.append(PLACEHOLDER.format(table))
            version.headers[table] = line
            version.order[table] = []
            for key, row in zip(ids, body):
                if key in version.rows:
                    raise Fallback(f"{key} is in more than one table")
                version.rows[key] = (table, row)
                version.order[table].append(key)
        else:
            version.skeleton.extend(body)
        i = j
    return version


def merge3(base, ours, theirs):
    """Three-way merge of one value: (result, conflict)."""
    if ours == theirs:
        return ours, False
    if ours == base:
        return theirs, False
    if theirs == base:
        return ours, False
    return None, True


def join_cells(parts: list[str]) -> str:
    return "|" + "|".join(parts) + "|"


@dataclass
class Result:
    table: str
    line: str | None = None  # merged row; None for a conflict
    ours: str | None = None
    theirs: str | None = None
    why: str = ""


def merge_row(key, base, ours, theirs, headers) -> list[tuple[str, Result]]:
    """Merge one ID; returns (placement key, result) pairs (two for an ID collision)."""
    value, conflict = merge3(base, ours, theirs)
    if not conflict:
        return [] if value is None else [(key, Result(value[0], value[1]))]
    if base is None:  # added on both sides with different rows: keep both, CI flags the ID
        return [(key, Result(ours[0], ours[1])), (key + "\x00theirs", Result(theirs[0], theirs[1]))]
    if ours is None or theirs is None:
        side = ours or theirs
        why = "deleted on one side, changed on the other"
        return [(key, Result(side[0], None, ours and ours[1], theirs and theirs[1], why))]
    table, table_conflict = merge3(base[0], ours[0], theirs[0])
    if table_conflict:
        return [(key, Result(ours[0], None, ours[1], theirs[1], "moved to different tables"))]
    b, o, t = cells(base[1]), cells(ours[1]), cells(theirs[1])
    extra: list[str] = []
    if not len(b) == len(o) == len(t):
        # One side appended columns to the table (and filled them in this row): merge the old
        # columns, keep the new ones from that side.
        wide = o if len(t) == len(b) else t if len(o) == len(b) else None
        wide_header = (headers["ours"] if wide is o else headers["theirs"]).get(table, "")
        old_header = headers["base"].get(base[0], "")
        if wide is None or len(wide) < len(b) or not appended(old_header, wide_header):
            return [(key, Result(table, None, ours[1], theirs[1], "the number of cells changed"))]
        extra = wide[len(b):]
        o, t = o[:len(b)], t[:len(b)]
    merged, clashes = [], []
    names = [c.strip() for c in cells(headers["ours"].get(table, "") or headers["theirs"].get(table, ""))]
    for index, (bc, oc, tc) in enumerate(zip(b, o, t)):
        cell, clash = merge3(bc, oc, tc)
        if clash:
            clashes.append(names[index] if index < len(names) else f"cell {index + 1}")
        merged.append(cell if not clash else oc)
    if clashes:
        why = "both sides changed " + ", ".join(clashes)
        return [(key, Result(table, None, ours[1], theirs[1], why))]
    return [(key, Result(table, join_cells(merged + extra)))]


def appended(old_header: str, new_header: str) -> bool:
    """True when the new header is the old one with columns appended at the end."""
    old, new = [c.strip() for c in cells(old_header)], [c.strip() for c in cells(new_header)]
    return bool(old) and len(new) > len(old) and new[:len(old)] == old


def git_merge_file(ours: str, base: str, theirs: str, labels: tuple[str, str, str]) -> tuple[str, int]:
    with tempfile.TemporaryDirectory(prefix="merge-registers.") as tmp:
        paths = []
        for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
            path = os.path.join(tmp, name)
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
            paths.append(path)
        args = ["git", "merge-file", "-p", "-L", labels[0], "-L", labels[1], "-L", labels[2], *paths]
        proc = subprocess.run(args, capture_output=True)
        if proc.returncode < 0 or proc.returncode > 127:
            raise RuntimeError(proc.stderr.decode("utf-8", "replace").strip() or "git merge-file failed")
        return proc.stdout.decode("utf-8"), proc.returncode


def place(order_ours, order_theirs, base_ids, wanted):
    """Order the placement keys of one table: ours' order, then theirs' new rows by their anchor."""
    out = [k for k in order_ours if k in wanted]
    placed = set(out)
    previous = None
    for key in order_theirs:
        if key in wanted and key not in placed:
            if previous is None:
                at = 0
            else:
                at = out.index(previous) + 1
                while at < len(out) and out[at] not in base_ids and out[at] not in order_theirs:
                    at += 1  # after the other side's new rows: merge order
            out.insert(at, key)
            placed.add(key)
        if key in placed:
            previous = key
    out.extend(k for k in wanted if k not in placed)
    return out


def merge_text(base_text: str, ours_text: str, theirs_text: str, path: str) -> tuple[str, list[str]]:
    """Merge the three versions; returns (text, conflict messages)."""
    base, ours, theirs = parse(base_text), parse(ours_text), parse(theirs_text)
    results: list[tuple[str, Result]] = []
    headers = {"base": base.headers, "ours": ours.headers, "theirs": theirs.headers}
    for key in sorted(set(base.rows) | set(ours.rows) | set(theirs.rows)):
        results += merge_row(key, base.rows.get(key), ours.rows.get(key), theirs.rows.get(key), headers)
    skeleton, text_conflicts = git_merge_file(
        "\n".join(ours.skeleton), "\n".join(base.skeleton), "\n".join(theirs.skeleton),
        ("ours", "base", "theirs"))
    lines = skeleton.split("\n")
    slots = {}
    for index, line in enumerate(lines):
        if line.startswith(PLACEHOLDER_PREFIX) and line.endswith(" -->"):
            table = line[len(PLACEHOLDER_PREFIX):-len(" -->")]
            if table in slots:
                raise Fallback(f"table {table} appears twice")
            slots[table] = index
    by_table: dict[str, list[tuple[str, Result]]] = {}
    for key, result in results:
        if result.table not in slots:
            raise Fallback(f"{key} belongs to table {result.table}, which the merge removed")
        by_table.setdefault(result.table, []).append((key, result))
    messages = []
    collided = sorted({key.split("\x00")[0] for key, _ in results if key.endswith("\x00theirs")})
    for key in collided:
        print(f"merge-registers: {path}: {key} was added on both sides with different rows; "
              "both are kept and CI Document IDs will report the collision", file=sys.stderr)
    if text_conflicts:
        messages.append(f"{path}: conflicting text outside the tables")
    base_ids = set(base.rows)
    fills = {}
    for table in slots:
        rows = dict(by_table.get(table, []))
        order_theirs = [k if not (k in ours.rows and k not in base.rows and k + "\x00theirs" in rows)
                        else k + "\x00theirs" for k in theirs.order.get(table, [])]
        keys = place(ours.order.get(table, []), order_theirs, base_ids, list(rows))
        header_line = header_of(lines, slots[table])
        width = len(cells(header_line)) if header_line else None
        if table not in base.headers or len(cells(base.headers[table])) == width:
            width = None  # the layout did not change: rows keep their own cell counts
        block = []
        for key in keys:
            result = rows[key]
            name = key.split("\x00")[0]
            if result.line is not None and width is not None and len(cells(result.line)) != width \
                    and base.rows.get(name, ("", None))[1] != result.line:
                result = Result(table, None, ours.rows.get(name, ("", None))[1],
                                theirs.rows.get(name, ("", None))[1],
                                f"{len(cells(result.line))} cells, but the table header has {width}")
            if result.line is not None:
                block.append(result.line)
                continue
            messages.append(f"{path}: conflict on {name} in table '{table.rsplit('#', 1)[0] or '(top)'}': {result.why}")
            block.append("<" * MARKER + f" ours ({name})")
            if result.ours is not None:
                block.append(result.ours)
            block.append("=" * MARKER)
            if result.theirs is not None:
                block.append(result.theirs)
            block.append(">" * MARKER + f" theirs ({name})")
        fills[slots[table]] = block
    out = []
    for index, line in enumerate(lines):
        out.extend(fills[index] if index in fills else [line])
    return "\n".join(out), messages


def header_of(lines: list[str], slot: int) -> str | None:
    """The header line of the table whose placeholder is at `slot` (header, separator, slot)."""
    if slot >= 2 and lines[slot - 2].startswith("|") and SEPARATOR_RE.match(lines[slot - 1].rstrip()):
        return lines[slot - 2]
    return None


def read(path: str) -> tuple[str, str]:
    with open(path, "rb") as handle:
        raw = handle.read().decode("utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    return raw.replace("\r\n", "\n"), newline


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    base_path, ours_path, theirs_path = argv[:3]
    path = argv[3] if len(argv) == 4 else ours_path
    try:
        (base, _), (ours, newline), (theirs, _) = read(base_path), read(ours_path), read(theirs_path)
    except (OSError, UnicodeDecodeError) as error:
        print(f"merge-registers: cannot read {error}", file=sys.stderr)
        return 2
    try:
        text, messages = merge_text(base, ours, theirs, path)
    except RuntimeError as error:
        print(f"merge-registers: {path}: {error}", file=sys.stderr)
        return 2
    except Fallback as reason:
        print(f"merge-registers: {path}: merged as text ({reason})", file=sys.stderr)
        try:
            text, conflicts = git_merge_file(ours, base, theirs, ("ours", "base", "theirs"))
        except RuntimeError as error:
            print(f"merge-registers: {path}: {error}", file=sys.stderr)
            return 2
        messages = [f"{path}: conflicting text"] if conflicts else []
    with open(ours_path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text.replace("\n", newline) if newline != "\n" else text)
    for message in messages:
        print(f"merge-registers: {message}", file=sys.stderr)
    return 1 if messages else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
