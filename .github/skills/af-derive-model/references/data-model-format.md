# Data model format (`docs/data-model.md`)

The **logical** model (core ADR-0038, core ADR-0068), in the one erwin-compatible data model
convention: **tables** of a kind with surrogate keys, columns of a **domain**, relationships,
**validation rules** and subtype groups for what the product stores, and **computed values** for
what it returns without storing. It is derived from the conceptual model `docs/domain-model.md`
(format: `af-grilling`'s `references/domain-model-format.md`) and stays the source of truth at
every stage (core ADR-0039). Two managed scripts generate from it, and CI `Data model` fails on a
broken guardrail (GR-DATA, `.factory/policies.md`) or an outdated output:

- `scripts/data_model_ddl.py` → `docs/generated/schema.sql` (PostgreSQL 16);
- `scripts/data_model_package.py` → `docs/generated/data-model/`: the 11 CSV files of the erwin
  Web Portal export and `model.json` (core FR-42).

Migrations and indexes for performance belong to the backend stack (P4).

## Example

~~~markdown
# Data model – rental-desk

The logical relational model of what rental-desk stores. Derived from
`docs/domain-model.md`, prototype v1 (`docs/ux/acceptance/prototype-v1.md`) and
the register. Terms: `docs/GLOSSARY.md`.

![Logical ER diagram](generated/data-model/Rental%20Desk_logical.svg)
![Physical ER diagram](generated/data-model/Rental%20Desk_physical.svg)

## Relationships

| Parent | Child | Foreign key | Type | Phrase (parent → child) | Phrase (child → parent) | Cardinality (parents per child : children per parent) | On delete |
|---|---|---|---|---|---|---|---|
| customer | rental | customer_key | non-identifying | places | is placed by | 1 : 0..n | restrict |
| rental | rental_line | rental_key | identifying | contains | is part of | 1 : 1..n | cascade |
| rental_line | damage_report | rental_key, line_seq_num | non-identifying | results in | results from | 1 : 0..n | restrict |

## app_user
**App User** – A person who signs in to rental-desk through the identity provider. Created on the first sign-in; every row records who created and changed it.
Concept: user · System of record: identity provider
Kind: master · Subject areas: Users

| Column | Domain | Null | Key | Validation rule | Constraint | Class | Definition | Origin |
|---|---|---|---|---|---|---|---|---|
| app_user_key | Surrogate Key | no | PK | – | – | – | Surrogate key of the user. | – |
| subject_id | Identifier | no | AK1 | – | length 1..100 | personal | Subject of the user in the identity provider's tokens. | FR-07 |
| user_name | Name | yes | – | – | length 1..200 | personal | Name of the user shown in the history of a rental; null until the user sets it (the row is created from the token's subject alone). | FR-07 |

## customer
**Customer** – A person or company that rents equipment. Registered at the first rental and kept while the customer has rentals.
Concept: customer · System of record: rental-desk
Kind: master · Subject areas: Rentals · Exposed: yes

| Column | Domain | Null | Key | Validation rule | Constraint | Class | Definition | Origin |
|---|---|---|---|---|---|---|---|---|
| customer_key | Surrogate Key | no | PK | – | – | – | Surrogate key of the customer. | – |
| customer_uid | Public Identifier | no | AK2 | – | – | – | Identifier of the customer in the API. | – |
| customer_num | Entity Number | no | AK1 | – | pattern ^C-[0-9]{6}$ | – | Number of the customer printed on rental agreements. | FR-01 |
| customer_name | Name | no | – | – | length 1..200 | personal | Name shown on rentals and invoices. | FR-01; GLOSSARY customer |
| email_id | Identifier | no | – | – | length 3..100 | personal | Email address the rental confirmations go to. | FR-01; `web/src/domain/customer.ts` |
| tax_id | Identifier | yes | – | – | length 5..20 | confidential | Tax number of a company customer; null for a person. | SRC-01@v1 §2 |

## rental
**Rental** – An agreement under which a customer borrows equipment items for a period, from its draft to its closing or cancellation.
Concept: rental · System of record: rental-desk
Kind: transaction · Subject areas: Rentals · Exposed: yes

| Column | Domain | Null | Key | Validation rule | Constraint | Class | Definition | Origin |
|---|---|---|---|---|---|---|---|---|
| rental_key | Surrogate Key | no | PK | – | – | – | Surrogate key of the rental. | – |
| rental_uid | Public Identifier | no | AK2 | – | – | – | Identifier of the rental in the API. | – |
| rental_num | Entity Number | no | AK1 | – | pattern ^R-[0-9]{8}$ | – | Number of the rental printed on the agreement. | FR-02 |
| customer_key | Surrogate Key | no | FK | – | – | – | The customer who placed the rental. | FR-01 |
| rental_status_code | Code | no | – | Rental Status | – | – | Stage of the rental in its lifecycle. | FR-02; GLOSSARY rental |
| start_date | Date | no | – | – | – | – | First day of the rental. | FR-02 |
| end_date | Date | no | – | – | check: end_date >= start_date | – | Last day of the rental. | FR-02; BR-02 |
| deposit_amt | Amount | no | – | – | >= 0 | – | Deposit paid at hand-over, in currency_code. | FR-04; SRC-01@v1 §3 |
| currency_code | Code | no | – | – | pattern ^[A-Z]{3}$ | – | ISO 4217 code of the deposit's currency. | FR-04 |

## rental_line
**Rental Line** – One equipment item covered by a rental, numbered within the rental. It exists only as part of its rental.
Concept: relationship rental covers equipment item · System of record: rental-desk
Kind: transaction · Subject areas: Rentals

| Column | Domain | Null | Key | Validation rule | Constraint | Class | Definition | Origin |
|---|---|---|---|---|---|---|---|---|
| rental_key | Surrogate Key | no | PK, FK, AK1 | – | – | – | The rental that covers the item. Part of the primary key and AK1. | FR-02 |
| line_seq_num | Sequence Number | no | PK | – | >= 1 | – | Number of the line within its rental. Part of the primary key. | FR-02 |
| equipment_code | Code | no | AK1 | – | pattern ^EQ-[0-9]{6}$, rule: covered by at most one active rental (BR-01) | – | Asset code of the equipment item in the asset register. Part of AK1. | SRC-02@v1 §Assets; asset register |
| daily_rate_amt | Amount | no | – | – | > 0 | – | Daily rate agreed for the item, in currency_code. | FR-04 |
| currency_code | Code | no | – | – | pattern ^[A-Z]{3}$ | – | ISO 4217 code of the daily rate's currency. | FR-04 |

## damage_report
**Damage Report** – A record of damage found on an equipment item when it is returned. Recorded once and never changed.
Concept: damage report · System of record: rental-desk
Kind: event · Subject areas: Rentals

| Column | Domain | Null | Key | Validation rule | Constraint | Class | Definition | Origin |
|---|---|---|---|---|---|---|---|---|
| damage_report_key | Surrogate Key | no | PK | – | – | – | Surrogate key of the report. | – |
| rental_key | Surrogate Key | no | FK | – | rule: a line of a returned rental (BR-03) | – | The rental of the returned item. | FR-05 |
| line_seq_num | Sequence Number | no | FK | – | – | – | The line of the returned item within its rental. | FR-05 |
| damage_severity_code | Code | no | – | Damage Severity | – | – | How badly the item is damaged. | SRC-01@v1 §4 |
| damage_desc | Description | no | – | – | length 1..2000 | – | What the damage is and where. | FR-05 |
| repair_cost_amt | Amount | yes | – | – | range 0..100000 | – | Estimated repair cost, in currency_code; null until estimated. | FR-05 |
| currency_code | Code | yes | – | – | pattern ^[A-Z]{3}$ | – | ISO 4217 code of the repair cost's currency; null until estimated. | FR-05 |
| report_ts | Timestamp | no | – | – | – | – | When the damage was recorded. | FR-05 |

## Validation rules

### Rental Status
List – Stage of a rental in its lifecycle.

| Value | Display name |
|---|---|
| draft | Draft |
| active | Active |
| returned | Returned |
| closed | Closed |
| cancelled | Cancelled |

### Damage Severity
List – How badly a returned item is damaged.

| Value | Display name |
|---|---|
| minor | Minor |
| major | Major |
| total_loss | Total loss |

## Computed values

### rental_price
The total price of a rental, computed on request and not stored.

Computed from: the rental's lines (`rental_line.daily_rate_amt`) and the number of days
from `rental.start_date` to `rental.end_date`.

| Field | Domain | Null | Constraint | Origin |
|---|---|---|---|---|
| rental_uid | Public Identifier | no | an existing rental | FR-04 |
| price_amt | Amount | no | >= 0 | FR-04 |
| currency_code | Code | no | pattern ^[A-Z]{3}$ | FR-04 |
~~~

## Parts

| Part | Rule |
|---|---|
| Header | `# Data model – <product>`, one paragraph naming what it is derived from |
| Diagrams | two image links under the header paragraph to the generated `generated/data-model/<Model>_logical.svg` and `_physical.svg` (a space in the model name as `%20`); no hand-written diagram – a Mermaid `erDiagram` is a WARN (core US-30) |
| Relationships | `## Relationships`, one row per relationship: Parent, Child, Foreign key (the child's columns, comma-separated, paired in order with the parent's primary key), Type, both phrases, Cardinality, On delete |
| Type | `identifying` (the foreign key is part of the child's primary key), `non-identifying`, `subtype` (the child is a subtype of the parent and shares its key) |
| Cardinality | `<parents per child> : <children per parent>` = `1` or `0..1` : `0..n`, `1..n` or `0..1`. Parent `1` → every foreign key column is `Null: no`, `0..1` → `yes`; identifying and subtype relationships have parent `1`; a subtype is `1 : 0..1`. A minimum of `1..n` children is not enforceable in DDL: the application enforces it |
| On delete | `restrict`, `cascade` or `set null` (nullable, non-identifying only) |
| Table section | `## <table>`, then `**<Logical Name>** – <definition>`, then `Concept: <concept> · System of record: <owner>`, then the kind line, then the column table with exactly the header of the example |
| Kind line | `Kind: <kind> · Subject areas: <area>[, <area>]`, then optionally `· Exposed: yes` (the API exposes the table's rows), and for a subtype `· Supertype: <table> · Discriminator value: <value>`, for its supertype `· Discriminator: <column> (exclusive\|inclusive)` |
| Kind | `master` (reference or master data, changed in place), `transaction` (a business transaction with a lifecycle), `association` (resolves a many-to-many relationship), `event` (an insert-only business fact), `technical` (integration or infrastructure: outbox, change log), `subtype` (a subtype of another table) |
| Column | the physical name: lower snake case, ending with its domain's suffix |
| Domain | a domain of the catalogue below (or of the product's catalogue); it fixes the physical and logical datatype |
| Null | `yes` or `no` |
| Key | `PK` (several columns: a composite key), `AK<n>` (alternate key n; members in column order, so AK1 on two columns is AK1.1 and AK1.2), `FK` (the relationship says to which table); comma-separated; `–` when none |
| Validation rule | the name of a rule under `## Validation rules`, or `–` |
| Constraint | comma-separated, within the domain: `length a..b` (text domains, `b` at most the domain's length), `range a..b`, `> x`, `>= x`, `< x`, `<= x` (numeric domains), `pattern <regex>` (text domains; write a bar as `\|`; a comma stays in the regex unless what follows it starts another constraint), `check: <column> <op> <column>` (same ordered type; op `>=`, `<=`, `>`, `<`, `<>`), `rule: <text>` (a rule a check cannot hold: across tables or a process; cites its `BR-NN`; a comma stays in the text as in `pattern`); `–` when none |
| Class | `–`, or one or more of `personal` (identifies a person), `special` (a special category of GDPR art. 9, which is personal data too, so never beside `personal`), `confidential` (a business secret), comma-separated in that order: `personal`, `personal, confidential` (a trade secret about a person); one class is written alone, and `model.json` holds the classes as a list (`[]`, `["personal"]`; GR-DATA-015, core ADR-0093) |
| Definition | what the value is, with its unit or its foreign key's role; what null means for a nullable column |
| Origin | at least one of: a GLOSSARY term, an FR ID, a `BR-NN`, a prototype schema file, a source citation `SRC-NN@vN §<section>`; `–` only for `_key` and `_uid` columns |
| Validation rule section | `### <Rule Name>` (Title Case), then `List – <definition>` with a table `\| Value \| Display name \|` (values in lower snake case), or `Range <min>..<max> – <definition>` (numeric domains). Its physical name replaces every run of other characters than letters and digits with `_` |

## Domains

Core's catalogue (`scripts/data_model.py`). A product names its own catalogue in
`data-model.domains` (CSV `Domain,Replaces,Physical Name,Suffix,PostgreSQL Type,Logical
Datatype,Logical Datatype Length,Logical Datatype Scale,Definition`): it may rename a core domain
or change its logical datatype (`Replaces` = the core domain, `Suffix` and `PostgreSQL Type` empty
or unchanged) and add domains (no `Replaces`; a PostgreSQL type the generator writes), never change
a PostgreSQL type of core's. No two domains share a suffix; a column's name ends with its domain's
suffix (the longest matching one: `task_seq_num` is a Sequence Number). A column never overrides a
domain's length or precision: add a domain.

| Domain | Suffix | PostgreSQL | Logical |
|---|---|---|---|
| Surrogate Key | `_key` | `bigint` (identity on the primary key of an independent table) | HUGE |
| Public Identifier | `_uid` | `uuid` (`gen_random_uuid()`) | UUID |
| Hash Key | `_hash` | `bigint` | HUGE |
| Identifier | `_id` | `varchar(100)` | VARCHAR 100 |
| Entity Number | `_num` | `varchar(200)` | VARCHAR 200 |
| Code | `_code` | `varchar(20)` | VARCHAR 20 |
| Name | `_name` | `varchar(200)` | NVARCHAR 200 |
| Description | `_desc` | `varchar(4000)` | NVARCHAR 4000 |
| Text | `_txt` | `text` | TEXT |
| Value | `_val` | `varchar(4000)` | NVARCHAR 4000 |
| Flag | `_flag` | `boolean` | BOOLEAN |
| Sequence Number | `_seq_num` | `bigint` | HUGE |
| Quantity | `_qty` | `numeric(38,18)` | DECIMAL 38,18 |
| Percent | `_pct` | `numeric(38,18)` | DECIMAL 38,18 |
| Ratio / Factor | `_ratio` | `numeric(38,18)` | DECIMAL 38,18 |
| Amount | `_amt` | `numeric(38,18)` | DECIMAL 38,18 |
| Date | `_date` | `date` | DATE |
| Timestamp | `_ts` | `timestamp with time zone` | TIMESTAMP |
| Structure | `_json` | `jsonb` | TEXT |
| Binary | `_bin` | `bytea` | BLOB |

## Abbreviations

Core's list (`scripts/data_model.py`); a product adds its own in `data-model.abbreviations` (CSV
`Abbreviation,Word`). A word that has an abbreviation is always written abbreviated
(`order_num`, not `order_number`). Logical names are derived: each word of the physical name is
replaced by its full word or capitalised (`load_uom_key` → `Load Unit-Of-Measure Key`), and the
`**…**` line of a table must equal its derived name.

| Abbreviation | Word | Abbreviation | Word | Abbreviation | Word |
|---|---|---|---|---|---|
| `key` | Key | `uid` | UID | `hash` | Hash |
| `id` | Identifier | `num` | Number | `code` | Code |
| `name` | Name | `desc` | Description | `txt` | Text |
| `val` | Value | `flag` | Flag | `seq` | Sequence |
| `qty` | Quantity | `pct` | Percent | `ratio` | Ratio |
| `amt` | Amount | `date` | Date | `ts` | Timestamp |
| `json` | JSON | `bin` | Binary | `uom` | Unit-Of-Measure |
| `mfr` | Manufacturer | `assoc` | Association | `max` | Maximum |
| `min` | Minimum | | | | |

## Rules

The guardrails are GR-DATA (`.factory/policies.md`); the lint names the ID of every finding.

- Every concept of `docs/domain-model.md` that the product stores (`Stored by this
  product: yes`) is a table; the line `Concept:` names it, or `relationship <phrase>` for a
  table that resolves a many-to-many relationship. A concept owned by another system is never a
  table: it is a reference column (`equipment_code`, `<concept>_id`) whose Origin names the owner.
- Keys (GR-DATA-002, GR-DATA-003): an independent table's primary key is its one column
  `<table>_key`; a table that exists only within a parent takes the parent's key into its primary
  key through an identifying relationship (`rental_line`); an association's key is its two
  foreign keys; a subtype shares its supertype's key. A foreign key column is named `<parent key>`
  or `<role>_<parent key>`. Every master table has AK1 on its natural name or code (GR-DATA-007).
- Audit columns are generated, never written (GR-DATA-006): `<p>_create_ts`,
  `<p>_create_by_<user key>`, `<p>_update_ts`, `<p>_update_by_<user key>` for `master`,
  `transaction` and `association`, the two create columns for `event` and `technical`, none for
  `subtype` (`<p>` = `data-model.audit-prefix`, default `audit`), last in the table, each user
  column with its own relationship to the user table (`data-model.user-table`, default
  `app_user`, a master table every model with audit columns defines).
- A table the API exposes says `Exposed: yes` and has exactly one public identifier
  `<table>_uid` (Public Identifier, `Null: no`, an alternate key of its own); no other table has
  one, and the contract never names a `_key` column (GR-DATA-010, GR-DATA-013). The API calls
  the public identifier `id`, a foreign key `<parent>_key` `<parent>Id` and every other column
  by its name in camelCase; no two columns of an exposed table may map to the same API name
  (an Identifier `vendor_id` next to a foreign key `vendor_key`, GR-DATA-010).
- A closed list is a validation rule, never `enum(...)`; every rule is used by a column; one rule
  per concept (GR-DATA-008). A lifecycle becomes a status column bound to a list rule of its
  states.
- Definitions (GR-DATA-009): a table's says what a row is, who keeps it and its lifecycle (40
  characters or more); every column and relationship has one; ASCII punctuation only, no
  placeholder.
- The definition of a table is the GLOSSARY's meaning, copied unchanged; the same text stands in
  the domain model's Concepts table. Every business rule `BR-NN` is cited: in a `check:`, a
  `rule:` or an Origin.
- Precision and limits come from an FR, a business rule or a source, never a default; a
  missing one is a question for the maintainer. A quantity has a unit-of-measure foreign key, an
  amount a currency code (GR-DATA-014, a warning).
- Names are the GLOSSARY's English terms, singular, lower snake case, no PostgreSQL reserved word,
  at most 63 bytes – also every name generated from them (GR-DATA-001).

## Generated DDL

`python3 scripts/data_model_ddl.py` writes `docs/generated/schema.sql` (PostgreSQL 16);
`--check` writes nothing and fails on a finding or an outdated file. Never edit `schema.sql`;
change the model and regenerate it in the same commit. A change of the generated DDL is a
database change: it needs a migration in the backend stack.

- Types from the domains; `bigint GENERATED ALWAYS AS IDENTITY` on the surrogate primary key of an
  independent table, `DEFAULT gen_random_uuid()` on a public identifier, `DEFAULT now()` on the
  audit timestamps; the audit user columns are written by the application.
- Names: `pk_<table>`, `ak<n>_<table>` (unique), `if<n>_<table>` (an inversion-entry index on
  every relationship's foreign key, in relationship order), `fk_<parent>_<child>[_<role>]` (the
  relationship's Physical Name in the package), `ck_<table>_<column>` (the column's constraints
  and its validation rule together); a name over 63 bytes is an error.
- Comments: a table gets `<Logical Name>: <definition>`; a column `<Logical Name>: <definition>`,
  then `Class: <class>[, <class>].`, `Validation rule: <rule>.` and `Rule: <text>.` when present; a foreign
  key both phrases with the logical names and the cardinality. The database holds the same
  comments: from P4 a change of only a comment needs a migration that sets it, and the backend
  stack's schema comparison checks them (core ADR-0093).
- Computed values are not in the DDL. A model with `No stored entities` has no `schema.sql`.

## The model package

`python3 scripts/data_model_package.py` writes `docs/generated/data-model/` with the 11 CSV files
of the erwin Web Portal export, `<Model>_<Part>.csv` for Model Details, Schemas, ER Diagrams (the
subject areas), Domains, Tables, Columns, Relationships, Indexes, Index Members, Validation Rules
and Valid Values, in the export's headers, value vocabulary and byte format, and `model.json`
(`.factory/schemas/data-model.schema.json`) with what the CSV files cannot hold. `--check`
fails on a missing, changed or extra file and when a physical datatype differs from `schema.sql`
(GR-DATA-012). Never edit the package; product sync regenerates it.

`python3 scripts/data_model_diagram.py` then reads `model.json` and writes the logical and
physical ER diagrams `<Model>_logical.svg` and `<Model>_physical.svg` beside the CSV files, in
Information Engineering notation: a box per table with its name above it, primary key columns
above the line, foreign key columns marked `(FK)` in blue; the logical diagram uses logical names
and key markers `(AKn.m)` and `(IFn,AKn.m)` and leaves out technical tables and audit columns,
the physical diagram shows every table, column and relationship with physical names.
Non-identifying lines are dashed; a bar or a bar and a circle at the parent end, a crow's foot
with a circle or a bar (or a bar and a circle) at the child end; a subtype group is a half circle
under the supertype, with an X when exclusive. `--check` fails on a stale diagram or on its
geometry lint (GR-DATA-019); check both by eye before handoff (GR-DATA-020).

### Diagram placement

The diagrams are laid out automatically: subject areas as bands, parents above children, the user
table at the left edge of the physical diagram. To move tables, write the optional
`docs/data-model-layout.json` – by hand, or start from the current placement with
`python3 scripts/data_model_diagram.py --write-layout`:

```json
{
  "format": 1,
  "tables": {
    "app_user": [0, 1],
    "rental": [2, 1]
  },
  "logical": {},
  "physical": {
    "app_user": [0, 3]
  }
}
```

Each entry pins a table to a grid cell `[column, row]`; `tables` holds for both diagrams,
`logical` and `physical` override it for one (a technical table only in `tables` or `physical`).
Tables without an entry are placed automatically around the pinned ones; empty columns and rows
take no space. An unknown table, two tables in one cell or a malformed cell fails the command.
The file is the product's own: sync never writes it.

Organisation values are configuration, in the `data-model:` block of `.factory/factory.yaml`;
every key is optional:

```yaml
data-model:
  name: Rental Desk            # default: the product name in Title Case words
  schema: rental_desk          # default: the product name in snake case
  audit-prefix: audit
  user-table: app_user
  domains: ""                  # a product catalogue (CSV), see Domains
  abbreviations: ""            # product abbreviations (CSV), see Abbreviations
  export:
    file-name: ""              # default: the model name
    mart-path: ""
    er360-path: ""
    created-by: ""
    created-on: ""             # MM/DD/YYYY hh:mm AM; never the clock
    latest-version: 1
  entity-defaults:
    scd-type: Not SCD
    refresh-period: Monthly
    released-on-production: "No"
```

## The previous format (one release)

A model written before the convention (column header `| Column | Type | Null | Key | Constraint
| Class | Meaning | Origin |`) fails CI `Data model`, unless it carries the line
`Format: legacy – migrating in #<issue>` under its header paragraph: then `schema.sql` is
generated as before, the package is skipped and the check warns (core FR-42, core ADR-0068 point 11).
The product adds the line in a documentation-only pull request before it syncs the core release
that brings the convention, migrates its model, contract and package on the full path, and
removes the line. The next core release removes the legacy mode.

## Modelling tools

The repository is the source of truth: a change made in a modelling tool comes back as a
change of `docs/domain-model.md` or `docs/data-model.md`, never as an edited generated file.
Data architects SHOULD review the model from the package at the P3 gate; in erwin Data Modeler
the DDL also loads by Reverse Engineer (model type Logical/Physical, database PostgreSQL, from
the script).

## Computed values

A value the product returns but does not store (computed on request, from its own tables
or from other systems) gets a section under `## Computed values` instead of a table; a
product may have both (the example above). A product that stores nothing writes
`No stored entities: <reason>.` in place of the diagram links and the tables:

~~~markdown
# Data model – late-fee-service

Derived from `docs/domain-model.md`, SRC-01@v1 (Fee tariff) and the register.
Terms: `docs/GLOSSARY.md`.

No stored entities: fees are computed on request and not kept (domain model).

## Computed values

### late_fee
The amount a member owes in EUR for returning one loan after its due date.

Computed from: the loan's due and return dates (book-lending, by `loan_uid`) and the
daily rate of the tariff (SRC-01@v1 §Rates).

| Field | Domain | Null | Constraint | Origin |
|---|---|---|---|---|
| loan_uid | Public Identifier | no | an existing loan of book-lending | FR-02; book-lending contract |
| fee_amt | Amount | no | >= 0, two decimal places | FR-01; GLOSSARY late fee |
| currency_code | Code | no | pattern ^EUR$ | FR-01 |
~~~

| Part | Rule |
|---|---|
| Section | `### <value>` under `## Computed values`, in lower snake case, with a one-sentence meaning from the GLOSSARY |
| Computed from | one line naming every input with its origin (a table of this model, another product by reference, a source) |
| Field table | `\| Field \| Domain \| Null \| Constraint \| Origin \|`; Domain, Null, Constraint and Origin follow the column rules; no `enum(...)` |
