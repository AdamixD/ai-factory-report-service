#!/usr/bin/env python3
"""Draw the logical and physical ER diagrams of the data model package (US-30, GR-DATA-019).

Reads `docs/generated/data-model/model.json` (format 1, written by scripts/data_model_package.py)
and the optional hand-written placement `docs/data-model-layout.json`, and writes
`<Model>_logical.svg` and `<Model>_physical.svg` next to the CSV files: Information Engineering
notation in the reference examples' style, an automatic layout (subject areas as bands, parents
above children) with orthogonal lines routed around every box, and a geometry lint – no
overlapping boxes, no line through a box or a table name, no two lines on one segment, every line
end on its box's border (GR-DATA-019). The output is deterministic, so `--check` compares bytes.
Generated, never edited (ai-factory-core ADR-0068 point 9, FR-42). Standard library only.
"""

from __future__ import annotations

import argparse
import heapq
import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

PREFIX = "Data model diagrams:"
RULE = "GR-DATA-019"
VIEWS = ("logical", "physical")
LAYOUT_FORMAT = 1
MODEL_FORMAT = 1

# Geometry: every coordinate is a multiple of the grid step G (px).
G = 8
STUB = 3              # straight end of a line, in grid steps; it holds the end symbols
MARGIN = 1            # clearance a line keeps from a box or a table name, in grid steps
CORNER = 2            # no line end closer to a box corner, in grid steps
LABEL = 24            # the name strip above a box, px
PAD = 8               # text to the box's left side, px
ROW_H = 17            # column rows, px (as in the reference examples)
KEY_FIRST = 18        # box top to the first key baseline
SEP_GAP = 9           # last key baseline to the separator
REST_FIRST = 18       # separator to the first non-key baseline
BOTTOM = 11           # last baseline to the box bottom
EMPTY_REST = 12       # height of an empty non-key area
CANVAS = 4 * G        # margin around the drawing, px
BOX_GAP = 8           # the least space between two boxes with their names, px (lint)
ORIGIN = 14           # free grid steps left and above the cells, room for routing
GAPS = (64, 80, 104, 128, 160, 200)   # gaps between cells tried in turn, px
ROUNDS = 40           # negotiation rounds per gap
BEND = 4              # cost of a bend, in grid steps
HWEIGHT = 1.5         # weight of the distance estimate: near-shortest routes, much faster search
CROWDED = 3.0         # cost of a line end next to another line's end

# Style of the reference examples.
FONT = "Calibri, Carlito, sans-serif"
SIZE_NAME = 16.08
SIZE_COL = 13.4
SIZE_SUB = 12.06
FK_COLOUR = "#0048be"
DASH = "15,3"

# Advance widths for ASCII 32..126. Calibri's, which the free Carlito (SIL OFL 1.1) shares by
# design, in 1/2048 em; and Helvetica's (Arial shares them), in 1/1000 em, for viewers that fall
# back to sans-serif. A box is wide enough for its text in either font.
_CALIBRI = [463, 667, 821, 1020, 1038, 1464, 1397, 452, 621, 621, 1020, 1020, 511, 627, 517, 791,
            1038, 1038, 1038, 1038, 1038, 1038, 1038, 1038, 1038, 1038, 548, 548, 1020, 1020, 1020, 949,
            1831, 1185, 1114, 1092, 1260, 1000, 941, 1292, 1276, 516, 653, 1064, 861, 1751, 1322, 1356,
            1058, 1378, 1112, 941, 998, 1314, 1162, 1822, 1063, 998, 959, 628, 791, 628, 1020, 1020,
            596, 981, 1076, 866, 1076, 1019, 625, 964, 1076, 470, 490, 931, 470, 1636, 1076, 1080,
            1076, 1076, 714, 801, 686, 1076, 925, 1464, 887, 927, 809, 644, 943, 644, 1020]
_CALIBRI_BOLD = [463, 667, 898, 1020, 1038, 1493, 1443, 478, 638, 638, 1020, 1020, 528, 627, 547, 880,
                 1038, 1038, 1038, 1038, 1038, 1038, 1038, 1038, 1038, 1038, 565, 565, 1020, 1020, 1020, 949,
                 1840, 1241, 1148, 1084, 1291, 999, 940, 1305, 1292, 546, 678, 1120, 866, 1790, 1349, 1385,
                 1090, 1405, 1153, 968, 1014, 1337, 1211, 1856, 1128, 1064, 979, 665, 880, 665, 1020, 1020,
                 615, 1011, 1099, 857, 1099, 1031, 648, 971, 1099, 503, 523, 983, 503, 1666, 1099, 1101,
                 1099, 1099, 728, 817, 710, 1099, 969, 1526, 941, 970, 814, 704, 973, 704, 1020]
_SANS = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
         556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
         1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
         667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
         333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
         556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]
_SANS_BOLD = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
              556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,
              975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
              667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,
              333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
              611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584]

DIRS = ((1, 0), (0, 1), (-1, 0), (0, -1))   # 0 right, 1 down, 2 left, 3 up


class DiagramError(Exception):
    """An input the command cannot draw from: model.json or the placement file."""


def text_width(text: str, size: float, bold: bool = False) -> int:
    """Width of `text` in px, the larger of Calibri and the sans-serif fallback, rounded up."""
    first, second = (_CALIBRI_BOLD, _SANS_BOLD) if bold else (_CALIBRI, _SANS)
    a = sum(first[ord(c) - 32] if 32 <= ord(c) <= 126 else 2048 for c in text) / 2048
    b = sum(second[ord(c) - 32] if 32 <= ord(c) <= 126 else 1000 for c in text) / 1000
    return math.ceil(max(a, b) * size)


def up(px: int) -> int:
    """Round up to the grid."""
    return -(-px // G) * G


def fmt(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------- views


@dataclass
class Row:
    text: str
    fk: bool


@dataclass
class Box:
    key: str                          # the table's physical name, or "~sub:<supertype>"
    title: str
    keys: list[Row] = field(default_factory=list)
    rest: list[Row] = field(default_factory=list)
    symbol: dict | None = None        # a subtype group: {"exclusive": bool, "label": str}
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0
    label_w: int = 0

    @property
    def top(self) -> int:
        """Top of the box with its name strip."""
        return self.y - (0 if self.symbol else LABEL)

    def name_rect(self) -> tuple[int, int, int, int] | None:
        if self.symbol:
            return None
        return (self.x, self.y - LABEL, self.x + self.label_w + 4, self.y - 2)

    def outline(self) -> tuple[int, int, int, int]:
        return (self.x, self.top, self.x + self.w, self.y + self.h)


@dataclass
class Line:
    rid: int
    parent: str
    child: str
    dashed: bool
    parent_end: str                   # one | zero-one | none
    child_end: str                    # zero-many | one-many | zero-one | none
    net: str | None = None            # the lines of one subtype group share their trunk
    audit: bool = False
    points: list[tuple[int, int]] = field(default_factory=list)

    def label(self) -> str:
        return f"R/{self.rid} ({display(self.parent)} -> {display(self.child)})"


def display(key: str) -> str:
    return f"the subtype symbol of {key[5:]}" if key.startswith("~sub:") else key


@dataclass
class View:
    name: str
    title: str
    boxes: list[Box]
    lines: list[Line]
    user_table: str | None
    areas: dict[str, int]             # box key -> subject area index


def load_model(path: Path) -> dict:
    try:
        model = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise DiagramError(f"{path}: not readable as JSON ({e})") from None
    if not isinstance(model, dict) or model.get("format") != MODEL_FORMAT:
        raise DiagramError(f"{path}: format must be {MODEL_FORMAT}; regenerate it with scripts/data_model_package.py")
    for key in ("model", "domains", "tables", "relationships", "subtype_groups"):
        if key not in model:
            raise DiagramError(f"{path}: {key} is missing; regenerate it with scripts/data_model_package.py")
    if not isinstance(model["tables"], list):
        raise DiagramError(f"{path}: tables must be a list; regenerate it with scripts/data_model_package.py")
    for i, t in enumerate(model["tables"]):
        for key in ("physical", "name", "kind", "subject_areas", "columns"):
            if not isinstance(t, dict) or key not in t:
                raise DiagramError(f"{path}: tables[{i}].{key} is missing; regenerate it with scripts/data_model_package.py")
    return model


def build_view(model: dict, view: str) -> View:
    """The boxes and lines of one diagram (data-model.md View, Box, Line)."""
    logical = view == "logical"
    try:
        tables = [t for t in model["tables"] if not (logical and t["kind"] == "technical")]
        shown = {t["physical"]: t for t in tables}
        areas_order = list(model["model"]["subject_areas"])
        boxes: list[Box] = []
        areas: dict[str, int] = {}
        for t in tables:
            box = Box(t["physical"], t["name"] if logical else t["physical"])
            for c in t["columns"]:
                if logical and c["audit"]:
                    continue
                fk = bool(c["fk"])
                text = (c["name"] if logical else c["physical"]) + (" (FK)" if fk else "")
                if logical and c["ak"]:
                    marks = ([f"IF{n}" for n in c["if"]] if fk else []) + [f'AK{a["number"]}.{a["position"]}' for a in c["ak"]]
                    text += f' ({",".join(marks)})'
                (box.keys if c["pk"] else box.rest).append(Row(text, fk))
            boxes.append(box)
            first = t["subject_areas"][0] if t["subject_areas"] else ""
            areas[box.key] = areas_order.index(first) if first in areas_order else len(areas_order)
        lines: list[Line] = []
        grouped: set[int] = set()
        for g in model["subtype_groups"]:
            subs = [s for s in g["subtypes"] if s["table"] in shown]
            if g["supertype"] not in shown or not subs:
                continue
            sym = f'~sub:{g["supertype"]}'
            column = next((c for c in shown[g["supertype"]]["columns"] if c["physical"] == g["discriminator"]), None)
            if column is None:
                raise DiagramError(f'subtype group of {g["supertype"]}: no discriminator column {g["discriminator"]}')
            boxes.append(Box(sym, "", symbol={"exclusive": bool(g["exclusive"]),
                                              "label": column["name"] if logical else column["physical"]}))
            areas[sym] = areas[g["supertype"]]
            lines.append(Line(min(s["relationship"] for s in subs), g["supertype"], sym, False, "none", "none"))
            for s in subs:
                grouped.add(s["relationship"])
                lines.append(Line(s["relationship"], sym, s["table"], False, "none", "none", net=sym))
        for r in model["relationships"]:
            if r["id"] in grouped or r["parent"] not in shown or r["child"] not in shown or (logical and r["audit"]):
                continue
            card = r["cardinality"]
            child_end = {"0..n": "zero-many", "1..n": "one-many", "0..1": "zero-one"}[card["children_per_parent"]]
            parent_end = "zero-one" if card["parents_per_child"] == "0..1" else "one"
            lines.append(Line(r["id"], r["parent"], r["child"], r["type"] == "Non-Identifying",
                              parent_end, child_end, audit=bool(r["audit"])))
        title = f'{model["model"]["name"]} - {view} ({model["model"]["schema"]})'
        user = model["model"]["user_table"]
    except (KeyError, TypeError, ValueError, IndexError) as e:
        raise DiagramError(f"model.json does not follow format {MODEL_FORMAT}: {e!r}") from None
    keys = {b.key for b in boxes}
    for ln in lines:
        if ln.parent not in keys or ln.child not in keys:
            raise DiagramError(f"relationship R/{ln.rid} names a table that is not in the model")
    degree: dict[str, int] = {}
    for ln in lines:
        degree[ln.parent] = degree.get(ln.parent, 0) + 1
        degree[ln.child] = degree.get(ln.child, 0) + 1
    for b in boxes:
        measure(b, degree.get(b.key, 0))
    return View(view, title, boxes, lines, user if (not logical and user in keys) else None, areas)


def body_height(keys: int, rest: int) -> int:
    top = KEY_FIRST + ROW_H * (max(keys, 1) - 1) + SEP_GAP
    return top + (REST_FIRST + ROW_H * (rest - 1) + BOTTOM if rest else EMPTY_REST)


def measure(b: Box, degree: int) -> None:
    """Size a box on the grid; a box with many lines grows until each has its own end."""
    if b.symbol:
        b.label_w = text_width(b.symbol["label"], SIZE_SUB)
        b.w = up(36 + b.label_w + 2)
        b.h = 3 * G
        return
    b.label_w = text_width(b.title, SIZE_NAME, bold=True)
    widest = max([text_width(r.text, SIZE_COL) for r in b.keys + b.rest] + [0])
    b.w = up(max(widest + 2 * PAD, b.label_w + 4, 4 * G))
    b.h = up(body_height(len(b.keys), len(b.rest)))
    while len(ends(b)) < 2 * degree + 4:
        b.h += G


def ends(b: Box) -> list[tuple[int, int, int]]:
    """Possible line ends (grid x, grid y, outward side) on a box's border."""
    gx, gy, gw, gh = b.x // G, b.y // G, b.w // G, b.h // G
    if b.symbol:   # the supertype line enters the flat top, the subtype trunk leaves the bottom
        return [(gx + 2, gy, 3), (gx + 2, gy + gh, 1)]
    out = []
    for i in range(CORNER, gh - CORNER + 1):
        out.append((gx + gw, gy + i, 0))
        out.append((gx, gy + i, 2))
    for i in range(CORNER, gw - CORNER + 1):
        out.append((gx + i, gy + gh, 1))
    first_top = -(-(2 + b.label_w + 4 + G) // G) + 1      # right of the name and its margin
    for i in range(max(CORNER, first_top), gw - CORNER + 1):
        out.append((gx + i, gy, 3))
    return out


# ---------------------------------------------------------------- placement


def place_auto(v: View) -> dict[str, tuple[int, int]]:
    """Grid cells: subject areas as bands of columns, parents above children (research.md R3)."""
    order = {b.key: i for i, b in enumerate(v.boxes)}
    band_keys = sorted(set(v.areas.values()))
    band = {k: band_keys.index(a) + (1 if v.user_table else 0) for k, a in v.areas.items()}
    if v.user_table:
        band[v.user_table] = 0
    children: dict[str, list[str]] = {b.key: [] for b in v.boxes}
    for ln in v.lines:
        if not ln.audit and ln.parent != ln.child and ln.child not in children[ln.parent]:
            children[ln.parent].append(ln.child)
    parents: dict[str, list[str]] = {b.key: [] for b in v.boxes}
    state: dict[str, int] = {}
    post: list[str] = []
    for root in [b.key for b in v.boxes]:          # iterative depth-first search; back edges ignored
        if root in state:
            continue
        stack = [(root, iter(children[root]))]
        state[root] = 1
        while stack:
            k, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[k] = 2
                post.append(k)
                stack.pop()
            elif nxt not in state:
                parents[nxt].append(k)
                state[nxt] = 1
                stack.append((nxt, iter(children[nxt])))
            elif state[nxt] == 2:
                parents[nxt].append(k)
    rank: dict[str, int] = {}
    for k in reversed(post):
        rank[k] = max([rank[p] + 1 for p in parents[k] if p in rank] + [0])
    groups: dict[tuple[int, int], list[str]] = {}
    for b in v.boxes:
        groups.setdefault((band[b.key], rank[b.key]), []).append(b.key)
    nbands = max(band.values()) + 1
    width = [max([len(ks) for (bd, _), ks in groups.items() if bd == i] + [0]) for i in range(nbands)]
    start = [sum(width[:i]) for i in range(nbands)]
    pos: dict[str, float] = {}

    def assign() -> None:
        for (bd, _), ks in groups.items():
            for i, k in enumerate(ks):
                pos[k] = start[bd] + i

    def bary(k: str, near: list[str]) -> float:
        return sum(pos[p] for p in near) / len(near) if near else pos[k]

    assign()
    top = max(rank.values())
    for sweep in range(4):
        down = sweep % 2 == 0
        for r in (range(1, top + 1) if down else range(top - 1, -1, -1)):
            for (bd, rr), ks in sorted(groups.items()):
                if rr == r:
                    ks.sort(key=lambda k: (bary(k, parents[k] if down else [c for c in children[k] if k in parents[c]]), order[k]))
        assign()
    cells: dict[str, tuple[int, int]] = {}
    for (bd, r), ks in sorted(groups.items()):
        lo, hi = start[bd], start[bd] + width[bd] - 1
        prev = lo - 1
        for i, k in enumerate(ks):
            want = round(bary(k, parents[k]))
            c = min(max(want, prev + 1), hi - (len(ks) - i - 1))
            cells[k] = (c, r)
            prev = c
        for k in ks:
            pos[k] = cells[k][0]
    return cells


def load_layout(path: Path, model: dict) -> dict:
    """The placement file (contracts/layout-file.md), validated; {} when there is none."""
    if not path.is_file():
        return {}
    where = str(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise DiagramError(f"{where}: not readable as JSON ({e})") from None
    if not isinstance(data, dict):
        raise DiagramError(f"{where}: must be a JSON object")
    for key in data:
        if key not in ("format", "tables", "logical", "physical"):
            raise DiagramError(f"{where}: {key}: unknown key")
    if data.get("format") != LAYOUT_FORMAT:
        raise DiagramError(f"{where}: format: must be {LAYOUT_FORMAT}")
    kinds = {t["physical"]: t["kind"] for t in model["tables"]}
    out = {}
    for key in ("tables", "logical", "physical"):
        cells = data.get(key, {})
        if not isinstance(cells, dict):
            raise DiagramError(f"{where}: {key}: must be an object of table -> [column, row]")
        for table, cell in cells.items():
            if table not in kinds:
                raise DiagramError(f"{where}: {key}.{table}: the model has no such table")
            if key == "logical" and kinds[table] == "technical":
                raise DiagramError(f"{where}: {key}.{table}: a technical table is not in the logical diagram")
            if (not isinstance(cell, list) or len(cell) != 2
                    or not all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in cell)):
                raise DiagramError(f"{where}: {key}.{table}: must be [column, row] with two non-negative integers")
        out[key] = {t: (c[0], c[1]) for t, c in cells.items()}
    for view in VIEWS:
        pinned = pinned_cells(out, view, kinds)
        seen: dict[tuple[int, int], str] = {}
        for table, cell in sorted(pinned.items()):
            if cell in seen:
                raise DiagramError(f"{where}: {view}: {seen[cell]} and {table} are both in cell {list(cell)}")
            seen[cell] = table
    return out


def pinned_cells(layout: dict, view: str, kinds: dict[str, str]) -> dict[str, tuple[int, int]]:
    cells = {t: c for t, c in layout.get("tables", {}).items() if not (view == "logical" and kinds[t] == "technical")}
    cells.update(layout.get(view, {}))
    return cells


def apply_layout(v: View, auto: dict[str, tuple[int, int]], pinned: dict[str, tuple[int, int]]) -> dict[str, tuple[int, int]]:
    """Pinned tables keep their cells; the others take theirs or the next free column of the row."""
    cells = dict(pinned)
    taken = set(cells.values())
    for b in v.boxes:
        if b.key in cells:
            continue
        c, r = auto[b.key]
        if b.symbol and b.key[5:] in pinned:
            c, r = pinned[b.key[5:]][0], pinned[b.key[5:]][1] + 1
        while (c, r) in taken:
            c += 1
        cells[b.key] = (c, r)
        taken.add((c, r))
    return cells


def geometry(v: View, cells: dict[str, tuple[int, int]], gap: int) -> None:
    """Cells to pixels; columns and rows without a box take no space."""
    cols = sorted({c for c, _ in cells.values()})
    rows = sorted({r for _, r in cells.values()})
    colw = {c: 0 for c in cols}
    rowh = {r: 0 for r in rows}
    for b in v.boxes:
        c, r = cells[b.key]
        colw[c] = max(colw[c], b.w)
        rowh[r] = max(rowh[r], b.h + (0 if b.symbol else LABEL))
    xs, x = {}, ORIGIN * G
    for c in cols:
        xs[c] = x
        x += colw[c] + gap
    ys, y = {}, ORIGIN * G
    for r in rows:
        ys[r] = y
        y += rowh[r] + gap
    for b in v.boxes:
        c, r = cells[b.key]
        b.x = xs[c] + ((colw[c] - b.w) // 2 // G) * G
        b.y = ys[r] + (0 if b.symbol else LABEL)


# ---------------------------------------------------------------- routing


class Router:
    """Negotiated-congestion routing on the grid (research.md R4). Lines may cross at right angles;
    they may not share a segment, turn where another line passes, or share an end, except the
    lines of one subtype group, which share their trunk."""

    def __init__(self, boxes: list[Box], x1: int, y1: int):
        self.boxes = {b.key: b for b in boxes}
        self.x0, self.y0, self.x1, self.y1 = 1, 1, x1, y1
        W = self.W = x1 + 2
        size = W * (y1 + 2)
        self.blocked = bytearray(size)
        self.no_h = bytearray(size)       # ring of line ends: no line runs along the side there
        self.no_v = bytearray(size)
        for b in boxes:
            rects = [b.outline() if b.symbol else (b.x, b.y, b.x + b.w, b.y + b.h)]
            if b.name_rect():
                rects.append(b.name_rect())
            for rx0, ry0, rx1, ry1 in rects:
                for gy in range(ry0 // G - MARGIN, -(-ry1 // G) + MARGIN + 1):
                    for gx in range(rx0 // G - MARGIN, -(-rx1 // G) + MARGIN + 1):
                        self.blocked[gy * W + gx] = 1
            bx0, bx1, by0, by1 = b.x // G, (b.x + b.w) // G, b.y // G, (b.y + b.h) // G
            for d in range(MARGIN + 1, STUB + 1):
                for gx in range(bx0, bx1 + 1):
                    self.no_h[(by0 - d) * W + gx] = 1
                    self.no_h[(by1 + d) * W + gx] = 1
                for gy in range(by0, by1 + 1):
                    self.no_v[gy * W + bx0 - d] = 1
                    self.no_v[gy * W + bx1 + d] = 1
        self.count = ([0] * size, [0] * size, [0] * size)   # lines passing horizontally, vertically, turning or ending
        self.hist = [0.0] * size
        self.paths: dict[int, list[int]] = {}
        self.kinds: dict[int, list[int]] = {}
        self.nets: dict[int, str | None] = {}
        self.netuse: dict[str, dict[int, int]] = {}
        self.ends_of = {k: ends(b) for k, b in self.boxes.items()}

    def stub(self, p: tuple[int, int, int]) -> list[int]:
        dx, dy = DIRS[p[2]]
        return [(p[1] + dy * i) * self.W + p[0] + dx * i for i in range(STUB + 1)]

    def cost(self, n: int, kind: int, pres: float, net: str | None) -> float:
        """Congestion cost of a point used straight (0 horizontal, 1 vertical) or as a turn or end (2)."""
        ch, cv, cx = self.count
        c = (ch[n] + cx[n]) if kind == 0 else (cv[n] + cx[n]) if kind == 1 else (ch[n] + cv[n] + cx[n])
        if c and net is not None:
            c = max(c - self.netuse.get(net, {}).get(n, 0), 0)
        return c * pres + self.hist[n]

    def end_cost(self, p: tuple[int, int, int], pres: float, net: str | None) -> float:
        s = self.stub(p)
        straight = 0 if p[2] in (0, 2) else 1
        c = self.cost(s[0], 2, pres, net) + sum(self.cost(n, straight, pres, net) for n in s[1:-1])
        step = 1 if p[2] in (1, 3) else self.W       # neighbouring ends along the side
        cx = self.count[2]
        if net is None:
            c += CROWDED * ((cx[s[0] - step] > 0) + (cx[s[0] + step] > 0))
        return c

    def candidates(self, ln: Line) -> tuple[list, list]:
        blocked = self.blocked
        src = [p for p in self.ends_of[ln.parent] if not blocked[self.stub(p)[-1]]]
        dst = [p for p in self.ends_of[ln.child] if not blocked[self.stub(p)[-1]]]
        if ln.parent == ln.child:                   # a self relationship goes round a corner
            src = [p for p in src if p[2] in (0, 2)]
            dst = [p for p in dst if p[2] in (1, 3)]
        if ln.child.startswith("~sub:"):            # from the supertype's bottom
            src = [p for p in src if p[2] == 1] or src
        if ln.net is not None:                      # into the subtype's top where there is room
            dst = [p for p in dst if p[2] == 3] or dst
        return src, dst

    def search(self, ln: Line, pres: float) -> list[int] | None:
        """A* over (point, direction) from any free end of the parent to any of the child."""
        W, net = self.W, ln.net
        src, dst = self.candidates(ln)
        if not src or not dst:
            return None
        targets = {self.stub(p)[-1]: p for p in dst}
        tx0 = min(t % W for t in targets)
        tx1 = max(t % W for t in targets)
        ty0 = min(t // W for t in targets)
        ty1 = max(t // W for t in targets)
        x0, y0, x1, y1 = self.x0, self.y0, self.x1, self.y1
        blocked, no_h, no_v, hist = self.blocked, self.no_h, self.no_v, self.hist
        ch, cv, cx = self.count
        netuse = self.netuse.get(net) if net is not None else None
        push, pop = heapq.heappush, heapq.heappop
        best: dict[int, float] = {}
        prev: dict[int, int] = {}
        start: dict[int, tuple] = {}
        heap: list = []
        tick = 0

        def estimate(n: int) -> int:
            x, y = n % W, n // W
            return ((tx0 - x if x < tx0 else x - tx1 if x > tx1 else 0)
                    + (ty0 - y if y < ty0 else y - ty1 if y > ty1 else 0))

        for p in src:
            n = self.stub(p)[-1]
            st = n * 4 + p[2]
            g = self.end_cost(p, pres, net)
            if g < best.get(st, 1e18):
                best[st], prev[st], start[st] = g, -1, p
                push(heap, (g + HWEIGHT * estimate(n), tick, st))
                tick += 1
        goal, goal_cost, goal_prev = -2, 1e18, -1
        done: set[int] = set()
        while heap:
            _, _, st = pop(heap)
            if st == goal:
                break
            if st in done:
                continue
            done.add(st)
            g = best[st]
            n, d = st >> 2, st & 3
            if n in targets:
                tp = targets[n]
                turn = d != (tp[2] + 2) % 4
                total = (g + self.cost(n, 2 if turn else d & 1, pres, net) + self.end_cost(tp, pres, net)
                         + (BEND if turn else 0))
                if total < goal_cost:
                    goal_cost, goal_prev = total, st
                    push(heap, (total, tick, goal))
                    tick += 1
            x, y = n % W, n // W
            for nd in (d, (d + 1) & 3, (d + 3) & 3):
                if nd == 0:
                    if x >= x1:
                        continue
                    m = n + 1
                elif nd == 2:
                    if x <= x0:
                        continue
                    m = n - 1
                elif nd == 1:
                    if y >= y1:
                        continue
                    m = n + W
                else:
                    if y <= y0:
                        continue
                    m = n - W
                if blocked[m]:
                    continue
                if (no_v[n] and no_v[m]) if nd & 1 else (no_h[n] and no_h[m]):
                    continue
                kind = 2 if nd != d else d & 1
                c = (ch[n] + cx[n]) if kind == 0 else (cv[n] + cx[n]) if kind == 1 else (ch[n] + cv[n] + cx[n])
                if c and netuse:
                    c = max(c - netuse.get(n, 0), 0)
                ng = g + 1 + (BEND if kind == 2 else 0) + c * pres + hist[n]
                ns = m * 4 + nd
                if ng < best.get(ns, 1e18):
                    best[ns] = ng
                    prev[ns] = st
                    push(heap, (ng + HWEIGHT * estimate(m), tick, ns))
                    tick += 1
        if goal_prev < 0:
            return None
        path, s, first = [], goal_prev, goal_prev
        while s >= 0:
            path.append(s >> 2)
            first = s
            s = prev[s]
        path.reverse()
        return self.stub(start[first])[:-1] + path + self.stub(targets[goal_prev >> 2])[::-1][1:]

    def add(self, i: int, nodes: list[int], net: str | None) -> None:
        kinds = []
        for j, n in enumerate(nodes):
            if j == 0 or j == len(nodes) - 1:
                k = 2
            else:
                a, b = nodes[j - 1], nodes[j + 1]
                k = 0 if abs(a - b) == 2 else 1 if abs(a - b) == 2 * self.W else 2
            kinds.append(k)
            self.count[k][n] += 1
            if net is not None:
                use = self.netuse.setdefault(net, {})
                use[n] = use.get(n, 0) + 1
        self.paths[i], self.kinds[i], self.nets[i] = nodes, kinds, net

    def remove(self, i: int) -> None:
        if i not in self.paths:
            return
        net = self.nets[i]
        for n, k in zip(self.paths.pop(i), self.kinds.pop(i)):
            self.count[k][n] -= 1
            if net is not None:
                self.netuse[net][n] -= 1

    def conflicts(self) -> set[int]:
        users: dict[int, list[tuple[int, int]]] = {}
        for i in sorted(self.paths):
            for n, k in zip(self.paths[i], self.kinds[i]):
                users.setdefault(n, []).append((i, k))
        bad: set[int] = set()
        for n in sorted(users):
            us = users[n]
            for a in range(len(us)):
                for b in range(a + 1, len(us)):
                    (ia, ka), (ib, kb) = us[a], us[b]
                    if self.nets[ia] is not None and self.nets[ia] == self.nets[ib]:
                        continue
                    if ka == 2 or kb == 2 or ka == kb:
                        bad.update((ia, ib))
                        self.hist[n] += 1.0
        return bad

    def run(self, lines: list[Line]) -> list[Line]:
        """Route every line; return the lines left unrouted or in conflict (empty on success)."""
        pres = 0.5
        todo = list(range(len(lines)))
        for _ in range(ROUNDS):
            for i in todo:
                self.remove(i)
                nodes = self.search(lines[i], pres)
                if nodes is None:
                    return [lines[i]]
                self.add(i, nodes, lines[i].net)
            bad = self.conflicts()
            if not bad:
                W = self.W
                for i, ln in enumerate(lines):
                    ln.points = simplify([((n % W) * G, (n // W) * G) for n in self.paths[i]])
                return []
            todo = sorted(bad)
            pres *= 2.0
        return [lines[i] for i in todo]


def simplify(pts: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        a, b, c = out[-1], pts[i], pts[i + 1]
        if (a[0] == b[0] == c[0]) or (a[1] == b[1] == c[1]):
            continue
        out.append(b)
    out.append(pts[-1])
    return out


def route(v: View, cells: dict[str, tuple[int, int]]) -> list[str]:
    """Place and route, widening the gaps until every line has a route; errors if none works."""
    left: list[Line] = []
    for gap in GAPS:
        geometry(v, cells, gap)
        x1 = max(b.x + b.w for b in v.boxes) // G + ORIGIN
        y1 = max(b.y + b.h for b in v.boxes) // G + ORIGIN
        box = {b.key: b for b in v.boxes}

        def span(ln: Line) -> int:
            a, b = box[ln.parent], box[ln.child]
            return abs(a.x + a.w // 2 - b.x - b.w // 2) + abs(a.y + a.h // 2 - b.y - b.h // 2)

        order = sorted(v.lines, key=lambda ln: (ln.audit, span(ln), ln.rid, ln.child))
        for ln in v.lines:
            ln.points = []
        left = Router(v.boxes, x1, y1).run(order)
        if not left:
            normalise(v)
            return []
    for ln in v.lines:            # the boxes are drawn for inspection, without lines
        ln.points = []
    normalise(v)
    return [f"no route for {ln.label()} at the largest gap ({GAPS[-1]} px); move tables apart in the placement file"
            for ln in sorted(left, key=lambda ln: ln.rid)]


def normalise(v: View) -> None:
    """Move the drawing so that its content starts CANVAS px from the top left corner."""
    xs = [b.x for b in v.boxes] + [p[0] for ln in v.lines for p in ln.points]
    ys = [b.top for b in v.boxes] + [p[1] for ln in v.lines for p in ln.points]
    dx, dy = CANVAS - min(xs), CANVAS - min(ys)
    for b in v.boxes:
        b.x += dx
        b.y += dy
    for ln in v.lines:
        ln.points = [(x + dx, y + dy) for x, y in ln.points]


def canvas(v: View) -> tuple[int, int]:
    w = max([b.x + b.w for b in v.boxes] + [p[0] for ln in v.lines for p in ln.points]) + CANVAS
    h = max([b.y + b.h for b in v.boxes] + [p[1] for ln in v.lines for p in ln.points]) + CANVAS
    return w, h


# ---------------------------------------------------------------- lint (GR-DATA-019)


def inside(a: tuple[int, int], b: tuple[int, int], r: tuple[int, int, int, int]) -> bool:
    """True when the axis-parallel segment a-b has a point strictly inside rectangle r."""
    x0, y0, x1, y1 = r
    if a[0] == b[0]:
        lo, hi = sorted((a[1], b[1]))
        return x0 < a[0] < x1 and lo < y1 and hi > y0
    lo, hi = sorted((a[0], b[0]))
    return y0 < a[1] < y1 and lo < x1 and hi > x0


def on_border(p: tuple[int, int], b: Box) -> bool:
    x0, y0, x1, y1 = b.x, b.y, b.x + b.w, b.y + b.h
    return (p[0] in (x0, x1) and y0 <= p[1] <= y1) or (p[1] in (y0, y1) and x0 <= p[0] <= x1)


def lint(v: View) -> tuple[list[str], list[str]]:
    """The geometry lint: errors and warnings of GR-DATA-019 (research.md R6)."""
    errors: list[str] = []
    warns: list[str] = []
    for i, a in enumerate(v.boxes):
        ra = a.outline()
        for b in v.boxes[i + 1:]:
            rb = b.outline()
            if ra[0] < rb[2] + BOX_GAP and rb[0] < ra[2] + BOX_GAP and ra[1] < rb[3] + BOX_GAP and rb[1] < ra[3] + BOX_GAP:
                errors.append(f"boxes {display(a.key)} and {display(b.key)} overlap")
    box = {b.key: b for b in v.boxes}
    ends_at: dict[tuple[int, int], Line] = {}
    segments: list[tuple[Line, tuple[int, int], tuple[int, int]]] = []
    for ln in v.lines:
        if len(ln.points) < 2:
            errors.append(f"line {ln.label()} has no route")
            continue
        for p, k in ((ln.points[0], ln.parent), (ln.points[-1], ln.child)):
            if not on_border(p, box[k]):
                errors.append(f"line {ln.label()} does not end on the border of {display(k)}")
            other = ends_at.get(p)
            if other is not None and not (ln.net is not None and other.net == ln.net):
                errors.append(f"lines R/{other.rid} and R/{ln.rid} end at one point ({p[0]}, {p[1]})")
            ends_at.setdefault(p, ln)
        for a, b in zip(ln.points, ln.points[1:]):
            if a[0] != b[0] and a[1] != b[1]:
                errors.append(f"line {ln.label()} has a segment that is not horizontal or vertical")
                continue
            for blk in v.boxes:
                body = (blk.x, blk.y, blk.x + blk.w, blk.y + blk.h)
                if inside(a, b, body):
                    errors.append(f"line {ln.label()} passes through {display(blk.key)}")
                name = blk.name_rect()
                if name and inside(a, b, name):
                    errors.append(f"line {ln.label()} passes through the name of {display(blk.key)}")
            segments.append((ln, a, b))
    crossings = 0
    for i, (la, a1, a2) in enumerate(segments):
        for lb, b1, b2 in segments[i + 1:]:
            if la is lb or (la.net is not None and la.net == lb.net):
                continue
            av, bv = a1[0] == a2[0], b1[0] == b2[0]
            if av == bv:
                axis = 0 if av else 1
                if a1[axis] != b1[axis]:
                    continue
                o = 1 - axis
                lo = max(min(a1[o], a2[o]), min(b1[o], b2[o]))
                hi = min(max(a1[o], a2[o]), max(b1[o], b2[o]))
                if hi > lo:
                    first, second = sorted((la.rid, lb.rid))
                    errors.append(f"lines R/{first} and R/{second} share a segment at {'xy'[axis]}={a1[axis]}")
            else:
                (v1, v2), (h1, h2) = ((a1, a2), (b1, b2)) if av else ((b1, b2), (a1, a2))
                if min(h1[0], h2[0]) < v1[0] < max(h1[0], h2[0]) and min(v1[1], v2[1]) < h1[1] < max(v1[1], v2[1]):
                    crossings += 1
    tables = sum(1 for b in v.boxes if not b.symbol)
    if crossings > tables:
        warns.append(f"{crossings} line crossings for {tables} tables")
    if v.lines and all(ln.points for ln in v.lines):
        w, h = canvas(v)
        half = w + h
        for ln in v.lines:
            length = sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(ln.points, ln.points[1:]))
            if length > half:
                warns.append(f"line {ln.label()} is {length} px long, more than half the perimeter {2 * half} px")
    return sorted(set(errors)), warns


# ---------------------------------------------------------------- SVG


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def end_symbol(out: list[str], p: tuple[int, int], q: tuple[int, int], kind: str) -> None:
    """The end symbol at p, on a line leaving the box at p towards q (contracts/svg.md)."""
    dx = (q[0] > p[0]) - (q[0] < p[0])
    dy = (q[1] > p[1]) - (q[1] < p[1])
    nx, ny = -dy, dx

    def at(t: int, s: int) -> tuple[int, int]:
        return (p[0] + dx * t + nx * s, p[1] + dy * t + ny * s)

    def bar(t: int) -> None:
        a, b = at(t, -5), at(t, 5)
        out.append(f'<path d="M {a[0]} {a[1]} L {b[0]} {b[1]}"/>')

    def circle(t: int) -> None:
        c = at(t, 0)
        out.append(f'<circle cx="{c[0]}" cy="{c[1]}" r="3" fill="#fff"/>')

    def crow() -> None:
        tip = at(11, 0)
        for s in (-5, 5):
            a = at(0, s)
            out.append(f'<path d="M {a[0]} {a[1]} L {tip[0]} {tip[1]}"/>')

    if kind == "one":
        bar(8)
    elif kind == "zero-one":
        bar(8)
        circle(16)
    elif kind == "zero-many":
        crow()
        circle(16)
    elif kind == "one-many":
        crow()
        bar(16)


def row_text(x: int, y: int, r: Row) -> str:
    fill = f' fill="{FK_COLOUR}"' if r.fk else ""
    return f'<text x="{x}" y="{y}" font-size="{fmt(SIZE_COL)}"{fill}>{esc(r.text)}</text>'


def render(v: View) -> str:
    w, h = canvas(v)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
           f'font-family="{FONT}">',
           f"<title>{esc(v.title)}</title>",
           f'<rect x="0" y="0" width="{w}" height="{h}" fill="#fff"/>',
           '<g fill="none" stroke="#000" stroke-width="1">']
    for ln in sorted(v.lines, key=lambda ln: (ln.rid, ln.parent, ln.child)):
        if len(ln.points) < 2:
            continue
        d = " ".join(("M" if i == 0 else "L") + f" {x} {y}" for i, (x, y) in enumerate(ln.points))
        dash = f' stroke-dasharray="{DASH}"' if ln.dashed else ""
        out.append(f'<path d="{d}"{dash}/>')
        end_symbol(out, ln.points[0], ln.points[1], ln.parent_end)
        end_symbol(out, ln.points[-1], ln.points[-2], ln.child_end)
    out.append("</g>")
    for b in sorted(v.boxes, key=lambda b: b.key):
        if b.symbol:
            cx, top = b.x + 2 * G, b.y
            out.append(f'<path d="M {cx - 16} {top} A 16 16 0 0 0 {cx + 16} {top} Z" fill="#fff" stroke="#000"/>')
            if b.symbol["exclusive"]:
                out.append(f'<path d="M {cx - 6} {top + 2} L {cx + 6} {top + 13} M {cx + 6} {top + 2} '
                           f'L {cx - 6} {top + 13}" stroke="#000"/>')
            out.append(f'<path d="M {cx} {top + 16} L {cx} {b.y + b.h}" stroke="#000"/>')
            out.append(f'<text x="{cx + 20}" y="{top + 12}" font-size="{fmt(SIZE_SUB)}">{esc(b.symbol["label"])}</text>')
            continue
        out.append(f'<text x="{b.x + 2}" y="{b.y - 6}" font-size="{fmt(SIZE_NAME)}" font-weight="bold">'
                   f"{esc(b.title)}</text>")
        out.append(f'<rect x="{b.x}" y="{b.y}" width="{b.w}" height="{b.h}" fill="#fff" stroke="#000"/>')
        for i, r in enumerate(b.keys):
            out.append(row_text(b.x + PAD, b.y + KEY_FIRST + ROW_H * i, r))
        sep = b.y + KEY_FIRST + ROW_H * (max(len(b.keys), 1) - 1) + SEP_GAP
        out.append(f'<path d="M {b.x} {sep} L {b.x + b.w} {sep}" stroke="#000"/>')
        for i, r in enumerate(b.rest):
            out.append(row_text(b.x + PAD, sep + REST_FIRST + ROW_H * i, r))
    out.append("</svg>")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- command


@dataclass
class Result:
    files: dict[str, str]                       # file name -> SVG
    cells: dict[str, dict[str, tuple[int, int]]]  # view -> table -> cell
    errors: list[str]
    warns: list[str]


def draw(model: dict, layout: dict) -> Result:
    """Both diagrams of a model: SVG text, effective cells, lint findings."""
    kinds = {t["physical"]: t["kind"] for t in model["tables"]}
    result = Result({}, {}, [], [])
    for name in VIEWS:
        v = build_view(model, name)
        cells = apply_layout(v, place_auto(v), pinned_cells(layout, name, kinds))
        result.cells[name] = {k: c for k, c in cells.items() if not k.startswith("~sub:")}
        problems = route(v, cells)
        if problems:
            result.errors += [f"{name}: {p}" for p in problems]
        else:
            errors, warns = lint(v)
            result.errors += [f"{name}: {e}" for e in errors]
            result.warns += [f"{name}: {w}" for w in warns]
        result.files[f'{model["model"]["name"]}_{name}.svg'] = render(v)
    return result


def layout_text(cells: dict[str, dict[str, tuple[int, int]]]) -> str:
    """The placement file for the effective cells (contracts/layout-file.md)."""
    logical, physical = cells["logical"], cells["physical"]
    shared = {t: c for t, c in physical.items() if logical.get(t) == c}
    maps = {"tables": shared,
            "logical": {t: c for t, c in logical.items() if t not in shared},
            "physical": {t: c for t, c in physical.items() if t not in shared}}
    lines = ["{", f'  "format": {LAYOUT_FORMAT},']
    for i, key in enumerate(("tables", "logical", "physical")):
        items = sorted(maps[key].items())
        tail = "," if i < 2 else ""
        if not items:
            lines.append(f'  "{key}": {{}}{tail}')
            continue
        lines.append(f'  "{key}": {{')
        lines += [f'    {json.dumps(t)}: [{c[0]}, {c[1]}]' + ("," if j < len(items) - 1 else "")
                  for j, (t, c) in enumerate(items)]
        lines.append("  }" + tail)
    lines.append("}")
    return "\n".join(lines) + "\n"


def owned(path: Path) -> bool:
    return path.suffix == ".svg" and (path.stem.endswith("_logical") or path.stem.endswith("_physical"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model-json", default="docs/generated/data-model/model.json")
    parser.add_argument("--layout", default="docs/data-model-layout.json")
    parser.add_argument("--out-dir", help="default: the directory of --model-json")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="write nothing; fail on lint errors or outdated diagrams")
    mode.add_argument("--write-layout", action="store_true", help="write the current placement to --layout")
    args = parser.parse_args(argv)
    model_path = Path(args.model_json)
    out = Path(args.out_dir) if args.out_dir else model_path.parent
    present = sorted(p for p in out.iterdir() if p.is_file() and owned(p)) if out.is_dir() else []

    def fail(lines: list[str]) -> int:
        for line in lines:
            print(f"{PREFIX} ERROR {RULE} {line}", file=sys.stderr)
        return 1

    if not model_path.is_file():
        if args.write_layout:
            print(f"{PREFIX} {model_path} does not exist: nothing to place", file=sys.stderr)
            return 2
        if present:
            return fail([f"{p} has no {model_path}; remove it" for p in present])
        print(f"{PREFIX} ok (no {model_path})")
        return 0
    try:
        model = load_model(model_path)
        layout = load_layout(Path(args.layout), model)
        result = draw(model, layout)
    except DiagramError as e:
        return fail([str(e)])
    for w in result.warns:
        print(f"{PREFIX} WARN {RULE} {w}", file=sys.stderr)
    if result.errors:
        if not args.check and not args.write_layout and result.files:
            out.mkdir(parents=True, exist_ok=True)
            for name, text in result.files.items():
                (out / name).write_text(text, encoding="utf-8", newline="\n")
            print(f"{PREFIX} wrote the diagrams for inspection", file=sys.stderr)
        return fail(result.errors)
    if args.write_layout:
        Path(args.layout).write_text(layout_text(result.cells), encoding="utf-8", newline="\n")
        print(f"{PREFIX} wrote {args.layout}")
        return 0
    if args.check:
        problems = []
        for name, text in result.files.items():
            path = out / name
            if not path.is_file():
                problems.append(f"{path} is missing: run python3 scripts/data_model_diagram.py")
            elif path.read_bytes() != text.encode("utf-8"):
                problems.append(f"{path} is outdated: run python3 scripts/data_model_diagram.py")
        problems += [f"{p} is not a diagram of the current model: remove it" for p in present if p.name not in result.files]
        if problems:
            return fail(problems)
        print(f"{PREFIX} ok ({len(result.files)} diagrams current)")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    for p in present:
        if p.name not in result.files:
            p.unlink()
    for name, text in result.files.items():
        path = out / name
        if not path.is_file() or path.read_bytes() != text.encode("utf-8"):
            path.write_text(text, encoding="utf-8", newline="\n")
    print(f"{PREFIX} wrote {out} ({', '.join(sorted(result.files))})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
