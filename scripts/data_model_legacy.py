#!/usr/bin/env python3
"""Legacy mode: `docs/generated/schema.sql` from a model in the previous format (ADR-0038; ADR-0068 point 11).

Kept for one release, unchanged, for a model that carries the line
`Format: legacy – migrating in #<issue>`; `scripts/data_model_ddl.py` calls `parse` and `generate`
here for it. The core release after the migrating product's migration deletes this file.

`docs/data-model.md` is the logical model in the format of the `af-derive-model` skill
(`references/data-model-format.md`). This script turns it into PostgreSQL 16 DDL: tables,
`NOT NULL`, keys, checks and foreign keys with the delete rule, and the logical name, the
meaning, the data class and the rules of every table and column in `COMMENT ON`, with the
relationship phrases and the cardinality on every foreign key. The DDL is the exchange file
for data-modelling tools (erwin Data Modeler: Reverse Engineer from a script); it is
generated, never edited.

Usage:
  data_model_ddl.py [--model docs/data-model.md] [--out docs/generated/schema.sql] [--check]

Without --check the script writes --out. With --check it writes nothing and fails when the
model breaks the format or --out differs from the output. A product without the model (before
P3) passes unless --out exists; a model that stores nothing (`No stored entities: <reason>.`)
has no --out.

Exit code 0 = ok, 1 = model errors or an outdated file, 2 = usage. Standard library only.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

SKIPPED_SECTIONS = {"Relationships", "Computed values"}
CLASSES = {"–", "personal", "special", "confidential"}
NULLS = {"yes": True, "no": False}
ON_DELETE = {"restrict": "RESTRICT", "cascade": "CASCADE", "set null": "SET NULL"}
TYPES = {
    "uuid": "uuid",
    "text": "text",
    "integer": "integer",
    "boolean": "boolean",
    "date": "date",
    "timestamp": "timestamp with time zone",
    "json": "jsonb",
}
NUMERIC = {"integer", "decimal"}
ORDERED = {"integer", "decimal", "date", "timestamp"}
HEADER = ["Column", "Type", "Null", "Key", "Constraint", "Class", "Meaning", "Origin"]
RELATIONSHIPS_HEADER = ["Parent", "Child", "Foreign key", "Phrase (parent → child)", "Phrase (child → parent)",
                        "Cardinality (parents per child : children per parent)", "On delete"]
# Every key word reserved in PostgreSQL 16 (Appendix C): plain, "can be function or type" and
# "requires AS". None of them may name a table or a column without quoting.
RESERVED_WORDS = set(
    "all analyse analyze and any array as asc asymmetric authorization binary both case cast check "
    "collate collation column concurrently constraint create cross current_catalog current_date "
    "current_role current_schema current_time current_timestamp current_user default deferrable desc "
    "distinct do else end except false fetch for foreign freeze from full grant group having ilike in "
    "initially inner intersect into is isnull join lateral leading left like limit localtime "
    "localtimestamp natural not notnull null offset on only or order outer overlaps placing primary "
    "references returning right select session_user similar some symmetric system_user table "
    "tablesample then to trailing true union unique user using variadic verbose when where window "
    "with".split()
)
ACRONYMS = {"id": "ID", "url": "URL", "vat": "VAT"}
MAX_NAME_BYTES = 63
NUMBER = r"-?\d+(?:\.\d+)?"
DECIMAL = re.compile(r"^decimal\((\d+),\s*(\d+)\)$")
ENUM = re.compile(r"^enum\((.*)\)$")
SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")
HEADING = re.compile(r"^## (.+?)\s*$")
TITLE = re.compile(r"^\*\*(.+?)\*\* – (.+)$")
CONCEPT = re.compile(r"^Concept: (.+?) · System of record: (.+)$")
DIAGRAM = re.compile(r"^```mermaid\s*\n\s*erDiagram\b", re.MULTILINE)
NOTHING_STORED = re.compile(r"^No stored entities: .+", re.MULTILINE)
FK = re.compile(r"^FK → ([a-z][a-z0-9_]*)\.([a-z][a-z0-9_]*)$")
UK = re.compile(r"^UK(?:\(([^)]*)\))?$")
LENGTH = re.compile(r"^length (\d+)\.\.(\d+)$")
RANGE = re.compile(rf"^range ({NUMBER})\.\.({NUMBER})$")
COMPARE = re.compile(rf"^(>=|<=|>|<) ({NUMBER})$")
PATTERN = re.compile(r"^pattern (.+)$")
CHECK = re.compile(r"^check: ([a-z][a-z0-9_]*) (>=|<=|>|<|<>) ([a-z][a-z0-9_]*)$")
RULE = re.compile(r"^rule: (.+)$")
CARDINALITY = re.compile(r"^(1|0\.\.1) : (0\.\.n|1\.\.n)$")


@dataclass
class Column:
    name: str
    type: str
    nullable: bool
    keys: list[str]
    constraints: list[str]
    data_class: str
    meaning: str


@dataclass
class Table:
    name: str
    logical: str
    definition: str
    columns: list[Column] = field(default_factory=list)

    def column(self, name: str) -> Column | None:
        return next((c for c in self.columns if c.name == name), None)


@dataclass
class Relationship:
    parent: str
    child: str
    fk: str
    down: str
    up: str
    cardinality: str
    on_delete: str


def cells(line: str) -> list[str]:
    """Cells of a Markdown table row; `\\|` is a literal bar inside a cell."""
    parts = re.split(r"(?<!\\)\|", line.strip().strip("|"))
    return [c.strip().replace("\\|", "|") for c in parts]


def raw_split(text: str) -> list[str]:
    """Split on commas outside (), [] and {}, keeping each piece as written."""
    parts, depth, cur = [], 0, ""
    for ch in text:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    return parts + [cur]


def split_top(text: str) -> list[str]:
    """Split on commas outside (), [] and {}."""
    return [p.strip() for p in raw_split(text) if p.strip()]


CONSTRAINT_START = re.compile(r"^(length |range |>=? |<=? |pattern |check: |rule: )")


def constraint_parts(text: str) -> list[str]:
    """Constraints of a cell; a comma inside the text of `rule:` or the regex of `pattern` stays there."""
    parts: list[str] = []
    for piece in raw_split(text):
        if parts and parts[-1].lstrip().startswith(("rule: ", "pattern ")) and not CONSTRAINT_START.match(piece.strip()):
            parts[-1] += "," + piece
        else:
            parts.append(piece)
    return [p.strip() for p in parts if p.strip()]


def logical_name(name: str) -> str:
    return " ".join(ACRONYMS.get(w, w.capitalize()) for w in name.split("_"))


def base_type(typ: str) -> str:
    return typ.split("(")[0]


def too_long(name: str) -> bool:
    return len(name.encode("utf-8")) > MAX_NAME_BYTES


def tables_in(lines: list[str]) -> list[list[list[str]]]:
    """Markdown tables of a section as lists of rows (header first, separator dropped)."""
    found, current = [], []
    for line in lines:
        if line.startswith("|"):
            row = cells(line)
            if not all(re.fullmatch(r":?-{3,}:?", c) for c in row):
                current.append(row)
        elif current:
            found.append(current)
            current = []
    if current:
        found.append(current)
    return found


def check_name(kind: str, name: str, where: str, errors: list[str]) -> bool:
    """Lower snake case, not reserved, at most 63 bytes; False when the name is unusable."""
    if not SNAKE.match(name):
        errors.append(f"{where}: a {kind} name is lower snake case")
        return False
    if name in RESERVED_WORDS:
        errors.append(f"{where}: {name!r} is a PostgreSQL reserved word and cannot be a {kind} name")
    if too_long(name):
        errors.append(f"{where}: a {kind} name has at most {MAX_NAME_BYTES} bytes")
    return True


def parse_relationships(body: list[str], errors: list[str]) -> list[Relationship]:
    relationships: list[Relationship] = []
    grid = (tables_in(body) or [[]])[0]
    if grid and grid[0] != RELATIONSHIPS_HEADER:
        errors.append(f"Relationships: the table's header must be | {' | '.join(RELATIONSHIPS_HEADER)} |")
        return relationships
    for row in grid[1:]:
        if len(row) != len(RELATIONSHIPS_HEADER):
            errors.append(f"Relationships: row {row[:3]} has {len(row)} cells, not {len(RELATIONSHIPS_HEADER)}")
            continue
        parent, child, fk, down, up, card, delete = row
        where = f"Relationships {parent} → {child}"
        if not CARDINALITY.match(card):
            errors.append(f"{where}: cardinality {card!r} is not '<1|0..1> : <0..n|1..n>'")
        if delete not in ON_DELETE:
            errors.append(f"{where}: on delete {delete!r} is not one of {sorted(ON_DELETE)}")
        for phrase in (down, up):
            if not phrase or phrase == "–":
                errors.append(f"{where}: both phrases are required")
                break
        if any(r.child == child and r.fk == fk for r in relationships):
            errors.append(f"{where}: foreign key {child}.{fk} has two rows")
            continue
        relationships.append(Relationship(parent, child, fk, down, up, card, delete))
    return relationships


def parse_table(name: str, body: list[str], errors: list[str]) -> Table | None:
    title = next((m for m in map(TITLE.match, body) if m), None)
    if not title:
        errors.append(f"{name}: missing the line '**<Logical Name>** – <definition>'")
        return None
    if title.group(1) != logical_name(name):
        errors.append(f"{name}: logical name {title.group(1)!r} must be {logical_name(name)!r} (the table name in Title Case)")
    if not any(map(CONCEPT.match, body)):
        errors.append(f"{name}: missing the line 'Concept: <concept> · System of record: <owner>'")
    table = Table(name, title.group(1), title.group(2))
    grids = [g for g in tables_in(body) if g and g[0][:1] == ["Column"]]
    if not grids:
        errors.append(f"{name}: missing the column table")
        return None
    if grids[0][0] != HEADER:
        errors.append(f"{name}: the column table's header must be | {' | '.join(HEADER)} |")
        return None
    for row in grids[0][1:]:
        if len(row) != len(HEADER):
            errors.append(f"{name}: row {row[:1]} has {len(row)} cells, not {len(HEADER)} (write a bar in a regex as \\|)")
            continue
        col, typ, null, key, constraint, data_class, meaning, origin = row
        where = f"{name}.{col}"
        if not check_name("column", col, where, errors):
            continue
        if table.column(col):
            errors.append(f"{where}: the column is defined twice")
            continue
        if null not in NULLS:
            errors.append(f"{where}: Null is 'yes' or 'no', not {null!r}")
        if data_class not in CLASSES:
            errors.append(f"{where}: Class {data_class!r} is not one of {sorted(CLASSES)}")
        if not meaning or meaning == "–":
            errors.append(f"{where}: Meaning is required")
        if not origin:
            errors.append(f"{where}: Origin is required ('–' only for id and *_at columns)")
        elif origin == "–" and not (col == "id" or col.endswith("_at")):
            errors.append(f"{where}: Origin '–' is allowed only for technical columns (id, *_at)")
        keys = [] if key in ("–", "") else split_top(key)
        constraints = [] if constraint in ("–", "") else constraint_parts(constraint)
        table.columns.append(Column(col, typ, NULLS.get(null, False), keys, constraints, data_class, meaning))
    return table


def parse(text: str) -> tuple[list[Table], list[Relationship], list[str]]:
    errors: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        m = HEADING.match(line)
        if m:
            sections.append((m.group(1), []))
        elif sections:
            sections[-1][1].append(line)

    tables: list[Table] = []
    relationships: list[Relationship] = []
    for name, body in sections:
        if name == "Relationships":
            relationships += parse_relationships(body, errors)
            continue
        if name in SKIPPED_SECTIONS:
            continue
        if not check_name("table", name, f"section {name!r}", errors):
            continue
        if any(t.name == name for t in tables):
            errors.append(f"{name}: the table is defined twice")
            continue
        table = parse_table(name, body, errors)
        if table:
            tables.append(table)

    stores_nothing = bool(NOTHING_STORED.search(text))
    if tables and stores_nothing:
        errors.append("the model has tables and says 'No stored entities'; keep one")
    elif not tables and not stores_nothing and not errors:
        errors.append("no table: a product that stores nothing writes 'No stored entities: <reason>.'")
    if tables and not DIAGRAM.search(text):
        errors.append("missing the Mermaid erDiagram of the tables and relationships")
    return tables, relationships, errors


def sql_type(typ: str, where: str, errors: list[str]) -> tuple[str | None, list[str]]:
    if typ in TYPES:
        return TYPES[typ], []
    if m := DECIMAL.match(typ):
        precision, scale = int(m.group(1)), int(m.group(2))
        if precision < 1 or scale > precision:
            errors.append(f"{where}: decimal(p,s) needs 1 <= p and s <= p, not {typ!r}")
        return f"numeric({precision},{scale})", []
    if m := ENUM.match(typ):
        values = [v.strip() for v in m.group(1).split(",")]
        if not all(values) or len(set(values)) != len(values):
            errors.append(f"{where}: enum values are non-empty and distinct, not {typ!r}")
        return "text", values
    errors.append(f"{where}: unknown type {typ!r}")
    return None, []


def quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def column_checks(table: Table, col: Column, errors: list[str]) -> tuple[list[str], list[str]]:
    """SQL check expressions and `rule:` texts of one column."""
    where, kind = f"{table.name}.{col.name}", base_type(col.type)
    checks, rules = [], []
    for rule in col.constraints:
        if m := LENGTH.match(rule):
            low, high = int(m.group(1)), int(m.group(2))
            if kind != "text":
                errors.append(f"{where}: 'length' applies only to text")
            elif low > high:
                errors.append(f"{where}: 'length {low}..{high}' is empty")
            checks.append(f"char_length({col.name}) BETWEEN {low} AND {high}")
        elif m := RANGE.match(rule):
            if kind not in NUMERIC:
                errors.append(f"{where}: 'range' applies only to integer and decimal")
            elif float(m.group(1)) > float(m.group(2)):
                errors.append(f"{where}: '{rule}' is empty")
            checks.append(f"{col.name} BETWEEN {m.group(1)} AND {m.group(2)}")
        elif m := COMPARE.match(rule):
            if kind not in NUMERIC:
                errors.append(f"{where}: '{m.group(1)} x' applies only to integer and decimal")
            checks.append(f"{col.name} {m.group(1)} {m.group(2)}")
        elif m := PATTERN.match(rule):
            if kind != "text":
                errors.append(f"{where}: 'pattern' applies only to text")
            checks.append(f"{col.name} ~ {quote(m.group(1))}")
        elif m := CHECK.match(rule):
            left, op, right = m.groups()
            other = table.column(right)
            if left != col.name:
                errors.append(f"{where}: 'check:' starts with the column itself")
            elif other is None:
                errors.append(f"{where}: 'check:' names unknown column {right}")
            elif kind not in ORDERED or base_type(other.type) != kind:
                errors.append(f"{where}: 'check:' compares two columns of the same ordered type")
            else:
                checks.append(f"{left} {op} {right}")
        elif m := RULE.match(rule):
            rules.append(m.group(1))
        else:
            errors.append(
                f"{where}: constraint {rule!r} is not length a..b, range a..b, > / >= / < / <= x, "
                "pattern <regex>, check: <column> <op> <column> or rule: <text>"
            )
    return checks, rules


def generate(tables: list[Table], relationships: list[Relationship], source: str) -> tuple[str, list[str]]:
    errors: list[str] = []

    def ident(name: str) -> str:
        if too_long(name):
            errors.append(f"generated name {name} is longer than {MAX_NAME_BYTES} bytes; shorten the table or column names")
        return name

    by_name = {t.name: t for t in tables}
    out = [
        f"-- Generated from {source} by scripts/data_model_ddl.py. Do not edit: change the model and regenerate.",
        "-- Dialect: PostgreSQL 16. Logical names, meanings, data classes and rules are in COMMENT ON.",
        "-- erwin Data Modeler: Reverse Engineer, model type Logical/Physical, database PostgreSQL, from this script.",
        "",
    ]
    foreign_keys: list[tuple[Table, Column, str, str]] = []
    keys_of: dict[str, list[tuple[str, ...]]] = {}
    for table in tables:
        lines, checks_sql, pk, comments = [], [], [], []
        uniques: dict[tuple[str, ...], None] = {}
        declared: dict[str, set[tuple[str, ...]]] = {}
        for col in table.columns:
            where = f"{table.name}.{col.name}"
            typ, values = sql_type(col.type, where, errors)
            if typ is None:
                continue
            lines.append(f"    {col.name} {typ}{'' if col.nullable else ' NOT NULL'}")
            if values:
                listed = ", ".join(quote(v) for v in values)
                checks_sql.append(f"CONSTRAINT {ident(f'ck_{table.name}_{col.name}_enum')} CHECK ({col.name} IN ({listed}))")
            for key in col.keys:
                if key == "PK":
                    pk.append(col.name)
                elif fk := FK.match(key):
                    foreign_keys.append((table, col, fk.group(1), fk.group(2)))
                elif uk := UK.match(key):
                    members = tuple(m.strip() for m in (uk.group(1) or col.name).split(","))
                    if col.name not in members:
                        errors.append(f"{where}: UK({', '.join(members)}) does not include the column itself")
                    unknown = [m for m in members if not table.column(m)]
                    if unknown:
                        errors.append(f"{where}: UK names unknown columns {unknown}")
                    uniques[members] = None
                    declared.setdefault(col.name, set()).add(members)
                else:
                    errors.append(f"{where}: unknown key {key!r} (PK, UK, UK(<col>, <col>) or FK → <table>.<column>)")
            checks, rules = column_checks(table, col, errors)
            if checks:
                checks_sql.append(f"CONSTRAINT {ident(f'ck_{table.name}_{col.name}')} CHECK ({' AND '.join(checks)})")
            text = f"{logical_name(col.name)}: {col.meaning}"
            if col.data_class != "–":
                text += f" Class: {col.data_class}."
            if rules:
                text += " Rule: " + "; ".join(rules) + "."
            comments.append(f"COMMENT ON COLUMN {table.name}.{col.name} IS {quote(text)};")
        if not pk:
            errors.append(f"{table.name}: no PK")
            continue
        for members in uniques:
            for member in members:
                if table.column(member) and members not in declared.get(member, set()):
                    errors.append(f"{table.name}.{member}: member of UK({', '.join(members)}) without that key in its Key cell")
        keys_of[table.name] = [tuple(pk), *uniques]
        head = [f"CONSTRAINT {ident(f'pk_{table.name}')} PRIMARY KEY ({', '.join(pk)})"]
        head += [f"CONSTRAINT {ident(f'uk_{table.name}_' + '_'.join(m))} UNIQUE ({', '.join(m)})" for m in uniques]
        out.append(f"CREATE TABLE {table.name} (")
        out.append(",\n".join(lines + [f"    {c}" for c in head + checks_sql]))
        out.append(");")
        out.append(f"COMMENT ON TABLE {table.name} IS {quote(f'{table.logical}: {table.definition}')};")
        out.extend(comments)
        out.append("")

    by_fk = {(r.child, r.fk): r for r in relationships}
    used = set()
    for table, col, parent, parent_col in foreign_keys:
        where = f"{table.name}.{col.name}"
        if parent not in by_name or not by_name[parent].column(parent_col):
            errors.append(f"{where}: FK target {parent}.{parent_col} does not exist")
            continue
        if (parent_col,) not in keys_of.get(parent, []):
            errors.append(f"{where}: FK target {parent}.{parent_col} is not a single-column PK or UK")
        suffix = f"_{parent}_id"
        if col.name != f"{parent}_id" and not (col.name.endswith(suffix) and len(col.name) > len(suffix)):
            errors.append(f"{where}: a foreign key column is named {parent}_id or <role>_{parent}_id")
        rel = by_fk.get((table.name, col.name))
        if rel is None or rel.parent != parent:
            errors.append(f"{where}: no row in Relationships for parent {parent}, child {table.name}, foreign key {col.name}")
            continue
        used.add((table.name, col.name))
        m = CARDINALITY.match(rel.cardinality)
        if m and (m.group(1) == "1") == col.nullable:
            errors.append(f"{where}: Null must be '{'no' if m.group(1) == '1' else 'yes'}' for cardinality {rel.cardinality}")
        if rel.on_delete == "set null" and not col.nullable:
            errors.append(f"{where}: on delete 'set null' needs a nullable foreign key")
        role = "" if col.name == f"{parent}_id" else "_" + col.name[: -len(suffix)]
        name = ident(f"fk_{table.name}_{parent}{role}")
        out.append(
            f"ALTER TABLE {table.name} ADD CONSTRAINT {name} FOREIGN KEY ({col.name}) "
            f"REFERENCES {parent} ({parent_col}) ON DELETE {ON_DELETE.get(rel.on_delete, 'RESTRICT')};"
        )
        parent_name, child_name = by_name[parent].logical, table.logical
        phrases = f"{parent_name} {rel.down} {child_name}; {child_name} {rel.up} {parent_name}. Cardinality {rel.cardinality}."
        out.append(f"COMMENT ON CONSTRAINT {name} ON {table.name} IS {quote(phrases)};")
    for rel in relationships:
        if rel.parent not in by_name or rel.child not in by_name:
            errors.append(f"Relationships {rel.parent} → {rel.child}: both are tables of this model")
        elif (rel.child, rel.fk) not in used:
            errors.append(f"Relationships {rel.parent} → {rel.child}: column {rel.child}.{rel.fk} has no 'FK → {rel.parent}.<column>' key")
    return "\n".join(out).rstrip() + "\n", errors


def report(errors: list[str]) -> int:
    for error in errors:
        print(f"Data model: {error}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default="docs/data-model.md")
    parser.add_argument("--out", default="docs/generated/schema.sql")
    parser.add_argument("--check", action="store_true", help="write nothing; fail on model errors or an outdated --out")
    args = parser.parse_args(argv)
    model, out = Path(args.model), Path(args.out)
    if not model.exists():
        if out.exists():
            return report([f"{out} exists without {model}; remove it or write the model"])
        print(f"Data model: ok (no {model} yet)")
        return 0
    tables, relationships, errors = parse(model.read_text(encoding="utf-8"))
    if not tables and not errors:
        if out.exists():
            return report([f"{model} stores nothing; remove {out}"])
        print(f"Data model: ok ({model} stores nothing)")
        return 0
    ddl, more = generate(tables, relationships, args.model)
    errors += more
    if errors:
        return report(errors)
    if args.check:
        if not out.exists() or out.read_text(encoding="utf-8") != ddl:
            return report([f"{out} is outdated; run python3 scripts/data_model_ddl.py and commit it"])
        print(f"Data model: ok ({len(tables)} tables, {len(relationships)} relationships)")
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(ddl, encoding="utf-8")
    print(f"Data model: wrote {out} ({len(tables)} tables, {len(relationships)} relationships)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
