---
name: af-grilling
description: "Grill the maintainer about a feature, epic or product until every open decision is settled, recommending an answer to each. Use before /speckit-specify, before adding or changing requirements, or when asked to grill or stress-test a plan."
license: "MIT (adapted from mattpocock/skills; see LICENSE.txt)"
metadata:
  author: ai-factory-core
  upstream: "https://github.com/mattpocock/skills (grilling, grill-with-docs, domain-modeling)"
  upstream-commit: bbadaa631c37af594e5a05c9cefacd9956136b18
---

# af-grilling

Interview the maintainer relentlessly until you reach a shared understanding
(core FR-05, core ADR-0012). Map the work as a **design tree**: every decision branches into
the decisions that hang off it.

## Pick the level

- **Feature**: one issue, before `/speckit-specify` (as your agent invokes it).
  Short; the output is the grounded input.
- **Product or epic**: a new product, an epic, or new or changed requirements.
  Also read [references/product-level.md](references/product-level.md) and follow
  it alongside the steps below; it writes `docs/product.md` in the format of
  [references/product-format.md](references/product-format.md), and the glossary
  and the domain model in the format of
  [references/domain-model-format.md](references/domain-model-format.md).

## Steps

1. **Ground**. Read what the work touches: the issue, the rows of
   `docs/requirements/requirements.md` it concerns (by ID range), the ADRs they
   cite (`docs/adr/README.md` first), and the parts of `docs/product.md`,
   `docs/tech.md`, `docs/architecture.md` and `docs/GLOSSARY.md` that apply.
   Done when you can name every FR, NFR and ADR the work depends on, and have
   checked each: a requirement's status in the register's Status column, an
   ADR's in its frontmatter. Cite only rows that are not `deprecated` and ADRs
   that are not `superseded` or `rejected`. A conflict between documents (two
   ADRs, an ADR and a requirement, docs and code) becomes a decision in the
   first round.
2. **Find the frontier**: the decisions whose prerequisites are already settled.
   A decision that depends on an answer still open belongs to a later round.
   Facts are your job: look them up in the repository, yourself or with a helper agent
   where your tool can start one, and
   ask the maintainer only for decisions.
3. **Ask the round**: the whole frontier at once, one question per decision,
   each standing on its own, with
   your recommended option first and the reason in one line. Use the tool's
   structured question interface if it has one, otherwise numbered text. Word
   each question so "yes" accepts the recommendation. Wait for every answer.
4. **Reshape the tree**. Settled decisions push the frontier outward; when the
   maintainer asks for analysis instead of choosing, give a critical
   recommendation with its trade-offs and ask again. Repeat steps 2–4.
   Done when the frontier is empty: every branch visited, nothing silently
   assumed.
5. **Route the durable decisions** once the maintainer confirms the shared
   understanding:
   - architecturally significant → propose an ADR with the `af-adr` skill;
   - a new or changed requirement → the `af-requirements` skill;
   - feature-scoped → stays in the grounded input (it becomes the spec's
     Clarifications).
6. **Hand over** (feature level). Present the **grounded input** in the
   conversation; it is the description passed to `/speckit-specify`:
   - the issue and the cited IDs (FR, NFR, ADR);
   - each decision as `Q: … → A: …`;
   - what is out of scope, and follow-ups;
   - unknowns that remain, if any, as questions for clarify.

   Done when the maintainer confirms it is the shared understanding. The spec
   records the pairs under `## Clarifications`, and clarify does not ask them
   again (core ADR-0019).
