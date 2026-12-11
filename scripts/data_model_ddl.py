#!/usr/bin/env python3
"""Generate `docs/generated/schema.sql` from the logical data model (CI `Data model`, ADR-0038, ADR-0068).

`docs/data-model.md` is the logical model in the one data model convention of the
`af-derive-model` skill (`references/data-model-format.md`); `scripts/data_model.py` parses it,
adds the generated audit columns, relationships and indexes and runs the GR-DATA checks. This
script turns the result into PostgreSQL 16 DDL: tables with their domains' types, identity keys,
generated public identifiers and audit timestamps, `NOT NULL`, primary and alternate keys, checks
for constraints and validation rules, foreign keys with the delete rule, inversion-entry indexes,
and the logical names, definitions, data classes and rules in `COMMENT ON`. Generated, never
edited. The erwin export package of the same model is `scripts/data_model_package.py`'s.

A model in the previous format that carries `Format: legacy – migrating in #<issue>` is generated
by `scripts/data_model_legacy.py` as before, with a warning (FR-42; for one release, ADR-0068
point 11).

Usage:
  data_model_ddl.py [--model docs/data-model.md] [--out docs/generated/schema.sql]
                    [--config .factory/factory.yaml] [--check]

Without --check the script writes --out. With --check it writes nothing and fails when the model
breaks the convention or --out differs from the output. A product without the model (before P3)
passes unless --out exists; a model that stores nothing (`No stored entities: <reason>.`) has no
--out.

Exit code 0 = ok, 1 = model errors or an outdated file, 2 = usage. Standard library only.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_model as dm  # noqa: E402  (sibling module, managed with this script)

PREFIX = "Data model:"


def quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def check_sql(model: dm.Model, col: dm.Column) -> list[str]:
    """SQL conditions of one column: its Constraint items and its validation rule."""
    out: list[str] = []
    for item in col.constraints:
        if m := dm.LENGTH.match(item):
            out.append(f"char_length({col.physical}) BETWEEN {m.group(1)} AND {m.group(2)}")
        elif m := dm.RANGE.match(item):
            out.append(f"{col.physical} BETWEEN {m.group(1)} AND {m.group(2)}")
        elif m := dm.COMPARE.match(item):
            out.append(f"{col.physical} {m.group(1)} {m.group(2)}")
        elif m := dm.PATTERN.match(item):
            out.append(f"{col.physical} ~ {quote(m.group(1))}")
        elif m := dm.CHECK.match(item):
            out.append(" ".join(m.groups()))
    rule = model.rule(col.rule) if col.rule else None
    if rule and rule.kind == "list":
        out.append(f"{col.physical} IN ({', '.join(quote(v) for v, _ in rule.values)})")
    elif rule:
        out.append(f"{col.physical} BETWEEN {rule.minimum} AND {rule.maximum}")
    return out


def column_sql(model: dm.Model, col: dm.Column) -> str:
    d = model.domain_of(col)
    parts = [f"    {col.physical} {d.pg}"]
    if col.generated == "identity":
        parts.append("GENERATED ALWAYS AS IDENTITY")
    elif col.generated == "uuid":
        parts.append("DEFAULT gen_random_uuid()")
    elif col.generated == "now":
        parts.append("DEFAULT now()")
    if not col.nullable:
        parts.append("NOT NULL")
    return " ".join(parts)


def column_comment(model: dm.Model, col: dm.Column) -> str:
    text = f"{col.name}: {col.definition}"
    if col.data_class:
        text += f" Class: {', '.join(col.data_class)}."
    if col.rule:
        text += f" Validation rule: {col.rule}."
    rules = [m.group(1) for m in map(dm.BUSINESS_RULE.match, col.constraints) if m]
    if rules:
        text += " Rule: " + "; ".join(rules) + "."
    return text


def generate(model: dm.Model, source: str) -> str:
    out = [
        f"-- Generated from {source} by scripts/data_model_ddl.py. Do not edit: change the model and regenerate.",
        "-- Dialect: PostgreSQL 16. Logical names, definitions, data classes and rules are in COMMENT ON.",
        "-- The erwin export package of this model is docs/generated/data-model/ (scripts/data_model_package.py).",
        "",
    ]
    for t in model.tables:
        lines = [column_sql(model, c) for c in t.columns]
        indexes = [i for i in model.indexes if i.table == t.physical]
        lines += [f"    CONSTRAINT {i.physical} PRIMARY KEY ({', '.join(i.columns)})" for i in indexes if i.type == "PK"]
        lines += [f"    CONSTRAINT {i.physical} UNIQUE ({', '.join(i.columns)})" for i in indexes if i.type.startswith("AK")]
        for c in t.columns:
            conditions = check_sql(model, c)
            if conditions:
                lines.append(f"    CONSTRAINT ck_{t.physical}_{c.physical} CHECK ({' AND '.join(conditions)})")
        out.append(f"CREATE TABLE {t.physical} (")
        out.append(",\n".join(lines))
        out.append(");")
        out.append(f"COMMENT ON TABLE {t.physical} IS {quote(f'{t.name}: {t.definition}')};")
        out.extend(f"COMMENT ON COLUMN {t.physical}.{c.physical} IS {quote(column_comment(model, c))};" for c in t.columns)
        out.append("")
    for r in model.relationships:
        parent, child = model.table(r.parent), model.table(r.child)
        out.append(f"ALTER TABLE {r.child} ADD CONSTRAINT {r.physical} FOREIGN KEY ({', '.join(r.child_columns)}) "
                   f"REFERENCES {r.parent} ({', '.join(r.parent_columns)}) ON DELETE {dm.ON_DELETE[r.on_delete]};")
        phrases = (f"{parent.name} {r.down} {child.name}; {child.name} {r.up} {parent.name}. "
                   f"Cardinality {r.parents} : {r.children}.")
        out.append(f"COMMENT ON CONSTRAINT {r.physical} ON {r.child} IS {quote(phrases)};")
    if model.relationships:
        out.append("")
    for i in model.indexes:
        if i.type.startswith("IF"):
            out.append(f"CREATE INDEX {i.physical} ON {i.table} ({', '.join(i.columns)});")
    return "\n".join(out).rstrip() + "\n"


def report(findings: list) -> None:
    for f in findings:
        print(f"{PREFIX} {f}", file=sys.stderr)


def fail(messages: list[str]) -> int:
    for message in messages:
        print(f"{PREFIX} {message}", file=sys.stderr)
    return 1


def legacy(text: str, args: argparse.Namespace) -> tuple[str | None, int]:
    """The previous format behind the marker (FR-42): the legacy generator, with a warning."""
    import data_model_legacy as old  # noqa: PLC0415

    issue = dm.MARKER.search(text).group(1)
    print(f"{PREFIX} WARN FR-42 {args.model}: previous format kept by 'Format: legacy – migrating in #{issue}'; "
          "migrate to the data model convention before the legacy mode is removed (ADR-0068 point 11)", file=sys.stderr)
    tables, relationships, errors = old.parse(text)
    if not tables and not errors:
        return None, 0
    ddl, more = old.generate(tables, relationships, args.model)
    errors += more
    if errors:
        return None, fail(errors)
    return ddl, 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default="docs/data-model.md")
    parser.add_argument("--out", default="docs/generated/schema.sql")
    parser.add_argument("--config", default=".factory/factory.yaml")
    parser.add_argument("--check", action="store_true", help="write nothing; fail on model errors or an outdated --out")
    args = parser.parse_args(argv)
    model_path, out = Path(args.model), Path(args.out)
    if not model_path.exists():
        if out.exists():
            return fail([f"{out} exists without {model_path}; remove it or write the model"])
        print(f"{PREFIX} ok (no {model_path} yet)")
        return 0
    text = model_path.read_text(encoding="utf-8")
    kind = dm.detect(text)
    if kind == "previous":
        return fail([f"{model_path} is in the previous format: rewrite it in the data model convention "
                     f"({dm.FORMAT_REFERENCE}), or, for one release, add the line "
                     "'Format: legacy – migrating in #<issue>' (FR-42, ADR-0068 point 11)"])
    if kind == "legacy":
        if any(g and g[0] == dm.TABLE_HEADER for _, body in dm.sections_of(text) for g in dm.tables_in(body)):
            return fail([f"{model_path}: the legacy marker is only for a model in the previous format; remove it"])
        ddl, code = legacy(text, args)
        if code:
            return code
    else:
        model, findings = dm.build(text, Path(args.config), Path("."))
        report(findings)
        if dm.errors(findings):
            return 1
        ddl = generate(model, args.model) if model.tables else None
    if ddl is None:
        if out.exists():
            return fail([f"{model_path} stores nothing; remove {out}"])
        print(f"{PREFIX} ok ({model_path} stores nothing)")
        return 0
    if args.check:
        if not out.exists() or out.read_text(encoding="utf-8") != ddl:
            return fail([f"ERROR GR-DATA-012 {out} is outdated; run python3 scripts/data_model_ddl.py and commit it"])
        print(f"{PREFIX} ok ({out} is current)")
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(ddl, encoding="utf-8")
    print(f"{PREFIX} wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
