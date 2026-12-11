# Domain model format (`docs/domain-model.md`)

The **conceptual** model of a product (core ADR-0038): its business concepts, how they
relate, the business rules and the lifecycles, without keys or types. Product grilling (P0b)
writes it; `af-derive-model` completes it at P3 from the accepted prototype and the sources
and derives the logical model `docs/data-model.md` from it. Terms and their meanings live in
`docs/GLOSSARY.md`.

| Level | File | Content | Written by |
|---|---|---|---|
| Conceptual | `docs/domain-model.md` | concepts, definitions, relationships with two phrases and cardinalities, business rules, lifecycles; many-to-many allowed | `af-grilling` (P0b), completed by `af-derive-model` (P3) |
| Logical | `docs/data-model.md` | tables, columns, types, keys, constraints, data classes, meanings | `af-derive-model` (P3, changes P3–P5) |
| Physical | `docs/generated/schema.sql` | PostgreSQL DDL generated from the logical model | `scripts/data_model_ddl.py` |

## Example

~~~markdown
# Domain model (conceptual) – rental-desk

The business concepts of rental-desk and how they relate, independent of storage.
Terms and definitions: `docs/GLOSSARY.md`. Derived from product grilling
(2026-12-02), SRC-01@v1 and SRC-02@v1.

```mermaid
erDiagram
  CUSTOMER ||--o{ RENTAL : places
  RENTAL }o--|{ EQUIPMENT_ITEM : covers
  RENTAL ||--o{ DAMAGE_REPORT : "results in"
  EQUIPMENT_ITEM ||--o{ DAMAGE_REPORT : "is subject of"
```

## Concepts

| Concept | Definition | System of record | Stored by this product | Lifecycle |
|---|---|---|---|---|
| customer | A person or company that rents equipment. | rental-desk | yes | – |
| rental | An agreement under which a customer borrows equipment items for a period. | rental-desk | yes | [rental](#rental) |
| equipment item | One physical piece of equipment, identified by its asset code. | asset register (SRC-02@v1) | no, referenced by asset code | – |
| damage report | A record of damage found on an equipment item when it is returned. | rental-desk | yes | – |

## Relationships

| From | Phrase (from → to) | To | Phrase (to → from) | To per from | From per to | Origin |
|---|---|---|---|---|---|---|
| customer | places | rental | is placed by | 0..n | 1 | FR-01 |
| rental | covers | equipment item | is covered by | 1..n | 0..n | FR-02 |
| rental | results in | damage report | results from | 0..n | 1 | FR-05 |
| equipment item | is subject of | damage report | concerns | 0..n | 1 | FR-05 |

Read a row as: each customer places 0..n rentals; each rental is placed by 1 customer.

## Business rules

| ID | Rule | Origin |
|---|---|---|
| BR-01 | An equipment item is covered by at most one active rental at a time. | FR-03 |
| BR-02 | A rental ends on or after the day it starts. | FR-02 |
| BR-03 | A damage report is raised only for an item of a returned rental. | FR-05; SRC-01@v1 §4 |

## Lifecycles

### rental

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> active : equipment handed over
  draft --> cancelled : customer withdraws
  active --> returned : all items back
  returned --> closed : invoice settled
  cancelled --> [*]
  closed --> [*]
```
~~~

## Parts

Sections in this order: the header and one paragraph naming what the model is derived
from, the diagram, `## Concepts`, `## Relationships`, `## Business rules`, `## Lifecycles`
(one `###` per concept with states; `## Lifecycles` is left out when no concept has states).

| Part | Rule |
|---|---|
| Diagram | Mermaid `erDiagram` in crow's foot notation: concepts without attributes, names in upper snake case, every relationship of the table with its cardinality; the label is the phrase read from the first concept |
| Concepts | Concept (a GLOSSARY term, lower case, singular); Definition (the GLOSSARY's meaning, copied unchanged); System of record (this product, another product, or an external system with its source); Stored by this product (`yes`; `no, referenced by <key>`; or `no, computed on request` for a value the product returns without keeping it); Lifecycle (a link to its `###`, or `–`) |
| Relationships | From, Phrase (from → to), To, Phrase (to → from), To per from, From per to (each `1`, `0..1`, `0..n` or `1..n`), Origin; one sentence under the table shows how to read a row |
| Business rules | ID `BR-NN` (never reused, also after the rule is dropped), the rule in one sentence, Origin |
| Lifecycles | Mermaid `stateDiagram-v2`: the states, and each transition labelled with the event that causes it |
| Origin | an FR ID, a source citation `SRC-NN@vN §<section>`, a GLOSSARY term, or the grilling session with its date |

## Rules

- No keys, no types, no columns: they belong to the logical model.
- Every relationship has a verb phrase in both directions and a cardinality on each side;
  a cardinality, a system of record or a rule the sources and the maintainer have not
  settled is a question in grilling, never a default.
- A concept owned by another system is listed with that system as its system of record
  and `no, referenced by <key>`; it never becomes a table of this product.
- A many-to-many relationship stays one row here; the logical model resolves it into a
  table.
- Names are GLOSSARY terms, English, singular, without abbreviations except `ID`, `URL`,
  `VAT`. A new term goes into the GLOSSARY first (`references/product-level.md`).
- Update the model in the same pull request as the change that alters a concept, a
  relationship, a rule or a lifecycle; `docs/data-model.md` follows through
  `af-derive-model` once it exists.
