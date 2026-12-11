# Product- and epic-level grilling

Applies on top of the steps of `af-grilling` when the work is a product, an epic,
or new or changed requirements, including a **change request** (a change to the
requirements after the baseline; `af-requirements`). Here grilling also sharpens the **domain model**:
the language of the product, kept in `docs/GLOSSARY.md` and
`docs/domain-model.md`.

Product grilling writes three documents: the product's why (`docs/product.md`), its
language (`docs/GLOSSARY.md`) and its concepts (`docs/domain-model.md`).

## During the session

- **Challenge against the glossary.** When a term conflicts with
  `docs/GLOSSARY.md`, say so at once: "The glossary defines X as A, but you seem
  to mean B. Which is it?"
- **Sharpen fuzzy language.** For a vague or overloaded term, propose one
  canonical term and name what it is distinct from.
- **Bridge the languages.** Source materials may be Polish, English or mixed;
  the repository is English. Until a term is settled, quote the concept in both
  languages with its source ("`receptura` (SRC-01@v1 §2) – *formula* or
  *recipe*?"). Choose the canonical English term by meaning, not by dictionary:
  a false friend is a question, never a default.
- **Probe with scenarios.** Invent concrete edge cases that force the boundaries
  between concepts into the open (who owns what, what happens when one of them
  is removed or changes state).
- **Cross-check the repository.** When the maintainer states how something works,
  check `docs/` and the code; surface contradictions.
- **Collect requirements.** Each capability or quality the product must have
  becomes a candidate FR or NFR row with an EARS acceptance criterion; record
  them with the `af-requirements` skill after the round settles them.

## Writing the product description

At P0b, after intake and **before** the requirements are recorded, product grilling settles
the product's why and writes `docs/product.md` in the format of
[product-format.md](product-format.md): problem, users, North Star and input metrics, goals,
scope, non-goals, constraints (repository visibility, data, platform), links and sources –
at most one page, no feature list. Ask for each part the sources do not settle; write it only
from the product's sources and the product owner's answers. Each candidate FR then traces to a
goal (`G-<n>`); a requirement that serves no goal is a question in the round (a missing goal,
or out of scope).

For a **change request**, check the change against Scope and Non-goals first: a change that
leaves them is a decision for the product owner before any row is written. When the change
alters goals, scope, non-goals or users, `af-requirements` updates `docs/product.md` in the
same pull request. A product without the file (made before this format) backfills it in a
small `docs/` pull request at its next work.

## Writing the glossary

Write a term the moment it is resolved; do not batch. Create the file when the
first term is resolved if it does not exist. Format of `docs/GLOSSARY.md`:

```markdown
| Term | Meaning | Source terms |
|---|---|---|
| formula | A product's composition: phases and their raw materials in percentages. | receptura (SRC-01@v1), formula (SRC-04@v1) |
| order | A customer's request for goods; owns its order lines. | – |
```

- One row per term, the term in lower case unless it is a proper name; rows in
  alphabetical order when the table is new, appended otherwise.
- One or two sentences of meaning in the language of the domain. The glossary
  is a glossary only: implementation, decisions and plans go elsewhere.
- A term that replaces another: keep the old one with "Use *new term*."
- **Source terms**: every word the materials use for this concept, in its
  original language and spelling, each with the first source that uses it
  (`SRC-NN@vN`), comma-separated; `–` when no source names it. This column is
  the trace from a Polish source to an English requirement; the meaning stays
  English.

## Writing the domain model

`docs/domain-model.md` is the conceptual model: what the glossary cannot hold – the
concepts' relationships, systems of record, business rules and lifecycles – in the
format of [domain-model-format.md](domain-model-format.md) (core ADR-0038). Product
grilling (stage P0b) writes it; collect for each concept:

- its definition (the GLOSSARY row), its **system of record** (this product, another
  product, an external system) and whether this product stores it or only references
  it, and by which key;
- each relationship with a **verb phrase in both directions** and the **cardinality on
  each side** (`1`, `0..1`, `0..n`, `1..n`): probe it with a scenario ("can a rental
  have no items?");
- the **business rules** as `BR-NN`, each with its origin;
- the lifecycles: states and the events that move between them.

A cardinality, an owner or a rule nobody has settled is a question in the round, never a
default. Write the file when the first relationship is settled, and update it when a
session changes a concept, a relationship, a rule or a lifecycle. After a change request,
`af-requirements` writes the GLOSSARY and domain model change in the same pull request as
the change request's row. At P3 `af-derive-model` completes the model from the accepted
prototype and the sources before it derives `docs/data-model.md`.

## After the product session

When the session settled the product's requirements (stage P0b), the next step is
the development plan: run the `af-roadmap` skill (the P0 → P1 gate).
