#!/usr/bin/env python3
"""Generate the data model package `docs/generated/data-model/` (CI `Data model`, ADR-0068, FR-42).

From `docs/data-model.md` in the data model convention and the `data-model:` block of
`.factory/factory.yaml`, this script writes the 11 CSV files of the erwin Web Portal export –
`<Model>_<Part>.csv` for Model Details, Schemas, ER Diagrams (the subject areas), Domains, Tables,
Columns, Relationships, Indexes, Index Members, Validation Rules and Valid Values – in the export's
headers, column order, value vocabulary and byte format (UTF-8 without BOM, comma separated,
quotes only where needed, LF, no newline after the last record), and `model.json`
(`.factory/schemas/data-model.schema.json`), which holds what the CSV files cannot. It shares the
parser and the GR-DATA checks with `scripts/data_model_ddl.py` (`scripts/data_model.py`).
Generated, never edited; the diagrams (`*.svg`) in the same directory are not this script's.

A model in the previous format with `Format: legacy – migrating in #<issue>` has no package: the
script warns (FR-42) and fails only when a package file is left over.

Usage:
  data_model_package.py [--model docs/data-model.md] [--out-dir docs/generated/data-model]
                        [--schema docs/generated/schema.sql] [--config .factory/factory.yaml] [--check]

With --check the script writes nothing and fails when a file of the package is missing, differs or
is extra, or when a column's physical datatype differs from its type in --schema (GR-DATA-012).

Exit code 0 = ok, 1 = model errors or an outdated package, 2 = usage. Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_model as dm  # noqa: E402  (sibling module, managed with this script)

PREFIX = "Data model package:"
OWNED = ["Owner (Logical)", "Owner (Physical)", "Owner Type", "Name", "Physical Name", "Definition", "Comment"]
HEADERS = {
    "Model Details": ["File Name", "Mart Path", "ER360 Path", "Created On", "Created By", "Status", "Latest Version"],
    "Schemas": OWNED,
    "ER Diagrams": OWNED,
    "Domains": OWNED,
    "Tables": OWNED + ["Entity.Logical.Dimension SCD Type", "Entity.Logical.Data Refresh Period",
                       "Entity.Logical.Entity Released On Production"],
    "Columns": OWNED + ["Position", "Physical Datatype", "Physical Datatype Length", "Physical Datatype Scale",
                        "Logical Datatype", "Logical Datatype Length", "Logical Datatype Scale", "Nullability",
                        "Attribute.Logical.Measure additiveness", "Attribute.Logical.Dimension SCD Type", "Domain Name"],
    "Relationships": OWNED + ["Type", "Null Option Type", "Cardinality"],
    "Indexes": OWNED + ["Generate As Constraint", "Index Type"],
    "Index Members": OWNED + ["Position", "Sort Order"],
    "Validation Rules": OWNED + ["Type Value"],
    "Valid Values": OWNED + ["Display Name"],
}
MODEL_JSON = "model.json"
SCHEMA_COLUMN = re.compile(r"^    ([a-z][a-z0-9_]*) (.+?)(?: GENERATED ALWAYS AS IDENTITY| DEFAULT .+?)?(?: NOT NULL)?,?$")


def na(value: int | None) -> str:
    return "N/A" if value is None else str(value)


def render_csv(header: list[str], rows: list[list]) -> str:
    """The export's byte format: minimal quoting, LF, no newline after the last record."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    writer.writerows([[str(v) for v in row] for row in rows])
    return buf.getvalue().rstrip("\n")


def package(model: dm.Model) -> dict[str, str]:
    """File name -> content of every file this script owns."""
    cfg, name = model.config, model.config.name
    owner = [name, name, "Model"]
    export, defaults = dm.export_values(cfg), dm.entity_defaults(cfg)
    by_logical = sorted(model.tables, key=lambda t: t.name)
    rows: dict[str, list[list]] = {}
    rows["Model Details"] = [[export["file-name"], export["mart-path"], export["er360-path"], export["created-on"],
                              export["created-by"], export["status"], export["latest-version"]]]
    rows["Schemas"] = [owner + [cfg.schema, "", "", ""]]
    rows["ER Diagrams"] = [owner + [area, area, "", ""] for area in model.subject_areas()]
    rows["Domains"] = [owner + [d.name, d.physical_name, d.definition, ""] for d in model.domains]
    rows["Tables"] = [owner + [t.name, t.physical, t.definition, t.definition, defaults["scd-type"],
                               defaults["refresh-period"], defaults["released-on-production"]] for t in model.tables]
    rows["Columns"] = []
    for t in by_logical:
        for c in t.columns:
            d = model.domain_of(c)
            ptype, plen, pscale = d.physical()
            ltype, llen, lscale = d.logical
            rows["Columns"].append([t.name, t.physical, "Table", c.name, c.physical, c.definition, c.definition, c.position,
                                    ptype, na(plen), na(pscale), ltype, na(llen), na(lscale),
                                    "Null" if c.nullable else "Not Null", "n/a", "n/a", d.name])
    rows["Relationships"] = []
    for r in model.relationships:
        definition = dm.relationship_definition(model, r)
        rows["Relationships"].append(owner + [f"R/{r.id}", r.physical, definition, definition, dm.REL_TYPES[r.type],
                                              "Nulls Allowed" if r.parents == "0..1" else "Nulls Not Allowed",
                                              dm.EXPORT_CARDINALITY[r.children]])
    rows["Indexes"], members = [], []
    for t in by_logical:
        for i in [i for i in model.indexes if i.table == t.physical]:
            rows["Indexes"].append([t.name, t.physical, "Table", i.name, "", "", "", "true", i.type])
            for n, physical in enumerate(i.columns, 1):
                members.append([i.name, "", "Index", t.column(physical).name, physical, "", "", n, "ASC"])
    rows["Index Members"] = sorted(members, key=lambda r: (r[0], r[7]))
    rows["Validation Rules"] = [owner + [r.name, r.physical, r.definition, "", 2 if r.kind == "list" else 1]
                                for r in model.rules]
    values = [[r.name, r.physical, "Validation Rule", v, v, "", "", display] for r in model.rules for v, display in r.values]
    rows["Valid Values"] = sorted(values, key=lambda r: r[0].lower())
    files = {f"{name}_{part}.csv": render_csv(HEADERS[part], rows[part]) for part in HEADERS}
    files[MODEL_JSON] = model.to_json()
    return files


def schema_types(text: str) -> dict[tuple[str, str], str]:
    """(table, column) -> type, read from the CREATE TABLE statements of schema.sql."""
    types, table = {}, None
    for line in text.splitlines():
        if m := re.match(r"^CREATE TABLE ([a-z][a-z0-9_]*) \($", line):
            table = m.group(1)
        elif line.startswith(");"):
            table = None
        elif table and not line.strip().startswith("CONSTRAINT") and (m := SCHEMA_COLUMN.match(line)):
            types[(table, m.group(1))] = m.group(2)
    return types


def check_gr_data_012(model: dm.Model, schema: str) -> list[dm.Finding]:
    """The package's physical datatypes equal the types schema.sql generates."""
    out: list[dm.Finding] = []
    types = schema_types(schema)
    for t in model.tables:
        for c in t.columns:
            d = model.domain_of(c)
            written = types.get((t.physical, c.physical))
            if written != d.pg:
                out.append(dm.err("GR-DATA-012", f"{t.physical}.{c.physical}",
                                  f"the package says {d.pg} (domain {d.name}) but schema.sql has {written or 'no such column'}; "
                                  "regenerate both"))
    return out


def owned(path: Path) -> bool:
    return path.suffix == ".csv" or path.name == MODEL_JSON


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default="docs/data-model.md")
    parser.add_argument("--out-dir", default="docs/generated/data-model")
    parser.add_argument("--schema", default="docs/generated/schema.sql")
    parser.add_argument("--config", default=".factory/factory.yaml")
    parser.add_argument("--check", action="store_true", help="write nothing; fail on model errors or an outdated package")
    args = parser.parse_args(argv)
    model_path, out = Path(args.model), Path(args.out_dir)
    present = sorted(p for p in out.iterdir() if p.is_file() and owned(p)) if out.is_dir() else []

    def nothing(reason: str) -> int:
        if present:
            for p in present:
                print(f"{PREFIX} ERROR GR-DATA-012 {p} is left over: {reason}; remove it", file=sys.stderr)
            return 1
        print(f"{PREFIX} ok ({reason})")
        return 0

    if not model_path.exists():
        return nothing(f"no {model_path} yet")
    text = model_path.read_text(encoding="utf-8")
    kind = dm.detect(text)
    if kind == "previous":
        print(f"{PREFIX} {model_path} is in the previous format: rewrite it in the data model convention "
              f"({dm.FORMAT_REFERENCE}), or, for one release, add the line 'Format: legacy – migrating in #<issue>' "
              "(FR-42, ADR-0068 point 11)", file=sys.stderr)
        return 1
    if kind == "legacy":
        print(f"{PREFIX} WARN FR-42 {model_path}: previous format, no package until it migrates (ADR-0068 point 11)",
              file=sys.stderr)
        return nothing("legacy format: no package")
    model, findings = dm.build(text, Path(args.config), Path("."))
    for f in findings:
        print(f"{PREFIX} {f}", file=sys.stderr)
    if dm.errors(findings):
        return 1
    if not model.tables:
        return nothing(f"{model_path} stores nothing")
    files = package(model)
    if args.check:
        problems = []
        for name, content in files.items():
            path = out / name
            if not path.is_file():
                problems.append(f"{path} is missing")
            elif path.read_bytes() != content.encode("utf-8"):
                problems.append(f"{path} differs from the generator's output")
        problems += [f"{p} is not part of the package" for p in present if p.name not in files]
        schema = Path(args.schema)
        drift = check_gr_data_012(model, schema.read_text(encoding="utf-8")) if schema.is_file() else [
            dm.err("GR-DATA-012", str(schema), "missing; run python3 scripts/data_model_ddl.py")]
        for p in problems:
            print(f"{PREFIX} ERROR GR-DATA-012 {p}; run python3 scripts/data_model_package.py and commit the package",
                  file=sys.stderr)
        for f in drift:
            print(f"{PREFIX} {f}", file=sys.stderr)
        if problems or drift:
            return 1
        print(f"{PREFIX} ok ({len(files)} files current)")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    for p in present:
        if p.name not in files:
            p.unlink()
    for name, content in files.items():
        (out / name).write_bytes(content.encode("utf-8"))
    print(f"{PREFIX} wrote {out} ({len(files)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
