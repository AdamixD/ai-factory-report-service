# Format of `docs/product.md` (a product's one-page why)

`docs/product.md` says **why** the product exists: the "why" part of a PRD, at most one
page (about 60 lines). Product-level grilling writes it at P0b, after intake and before the
requirements are recorded, so every FR traces to one of its goals (core ADR-0022). It holds
no feature list: features are FR rows in `docs/requirements/requirements.md`, and the order of
work is `docs/roadmap.md`. Write it only from the product's own sources (`SRC-NN@vN`) and the
product owner's answers in the session; a fact neither gives is a question, never a default.

A change request that changes the goals, scope, non-goals or users updates it in the same pull
request (`af-requirements`); grilling for a change request checks the change against Scope and
Non-goals first. A product made before this format backfills the file in a small `docs/` pull
request at its next work (the router names the step).

```markdown
# <Product name>

<One sentence: what the product is and for whom.>

## Problem
<What hurts today, for whom, and how we know (SRC-NN@vN). Two to four sentences.>

## Users
| User | Goal | Their words |
|---|---|---|
| R&D chemist | composes and versions formulas | "receptura", "faza" (SRC-01@v1) |

## North Star and input metrics
- North Star: <the one measure of value delivered, with how it is measured>.
- Inputs: <two or three measures that move it>.

## Goals
- G-1 <an outcome, not a feature>.
- G-2 <…>.

## Scope
- <what the product covers, in the users' terms>.

## Non-goals
- <what it deliberately does not do, and why>.

## Constraints
- Repository visibility: <public (pilot, fictitious data only; core ADR-0046) or private>.
- Data: <what data it holds; personal or confidential data, if any>.
- Platform: <where and how it runs, integrations it must use>.

## Links
- Requirements: `docs/requirements/requirements.md` (an FR may cite its goal G-n in its Source).
- Roadmap: `docs/roadmap.md`. Glossary: `docs/GLOSSARY.md`.

## Sources
- SRC-NN@vN – <title>; grilling session <date>.
```

Rules:
- At most one page; every section present (`–` when a section is truly empty, with the reason).
- Goals are numbered `G-<n>`, never reused; an FR's Source cell may cite its goal (`G-1`).
- Users' words keep their language and spelling, as in the glossary's Source terms column.
- No feature list, no requirement text, no implementation: name the outcome and point to the
  register.
