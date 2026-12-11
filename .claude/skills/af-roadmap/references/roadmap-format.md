# Roadmap format (`docs/roadmap.md`)

```markdown
# Roadmap – formula-maker

## Stage
- Current: P1
- Stages: P0a, P0b, P1, P2, P3, P4, P5
- Gate: P2 – the product owner accepts prototype v1 (af-prototype)
- Done when: every Now item is done

## Now
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|
| E1 | Prototype v1 on mocks | – | – | in-progress | #11 | – |
| US-01 | Walking skeleton: layout, navigation, raw material list on mocks | FR-01 | – | done | #12 | – |
| US-02 | Edit phases and percentages of a formula | FR-02, FR-03 | US-01 | ready | #14 | – |

## Next
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|
| E2 | P2 acceptance of prototype v1 | FR-01, FR-02, FR-03 | E1 | planned | – | – |
| E3 | P3 data model and contract 0.x | FR-02 | E2 | needs-clarification | – | linear versions or variants? decide-at: P3 |

## Later
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|
| E5 | Backend: formulas | FR-02, FR-03 | E3 | planned | – | – |
| E6 | Costs | FR-07 | – | deferred | – | after the first release, if the PO asks again |
```

## Stage

| Item | Rule |
|---|---|
| Current | one stage of the list |
| Stages | a product whose stacks provide `ui` (`.factory/capabilities.json`, core ADR-0047): `P0a, P0b, P1, P2, P3, P4, P5`; without `ui`: `P0a, P0b, P3, P4, P5`; core (`kind: core`): `KM2, KM3, KM3b, KM4, KM5` |
| Gate | the next stage and what passes it, naming the skill that produces the evidence |
| Done when | a checkable condition |

| Stage | Meaning | Evidence that passes it |
|---|---|---|
| P0a | intake of source materials | sources archived (`af-intake`) |
| P0b | product grilling | accepted FR rows, glossary, the conceptual `docs/domain-model.md` (`af-grilling`) |
| P1 | prototype on mocks (`web/`) | every Now user story `done` |
| P2 | acceptance of the prototype | `docs/ux/acceptance/prototype-vN.md` (`af-prototype`) |
| P3 | data model and contract | `docs/data-model.md` with `docs/generated/schema.sql` passing CI `Data model`, valid `contracts/openapi.yaml` 0.x (`af-derive-model`) |
| P4 | backend against the contract | per the backend stack |
| P5 | delivery | per the product |

Without `ui`, P3 derives the contract from the sources (API collections,
sample payloads) and the domain model; there is no prototype.

Core's stages (core ADR-0044) are its milestones; each has one epic:

| Stage | Meaning | Evidence that passes it |
|---|---|---|
| KM2 | core runs its own process | annotated tag `v0.1.0` on `main` |
| KM3 | stacks as building blocks; products receive core by sync pull request | annotated tag `v0.2.0` |
| KM3b | core frozen for the closing pilot, the first pilot products' lessons in | annotated tag `v0.3.0` |
| KM4 | the closing pilot runs on `v0.3.x`; core takes fixes only | the maintainer records the end of the pilot |
| KM5 | core `v1.0.0` | annotated tag `v1.0.0` |

In core, an area epic the maintainer schedules before the next stage's epic stands
first in Next with its known items, and the stage move brings it into Now as the
current epic; the stage table and its evidence do not change (core #332 R4-4).

## Items

One table per horizon with exactly the header above. Columns:

| Column | Rule |
|---|---|
| ID | `E<n>` (epic), `US-<nn>` (user story) or `T-<nn>` (task); unique; never reused, also after `dropped` |
| Item | one sentence, in English |
| FR | FR IDs, comma-separated, or `–`; never a `deprecated` row (a `dropped` item after a change request cites the replacing FR or `–`; its Notes carry the trace) |
| After | IDs that must be `done` first, comma-separated, or `–`; no cycles |
| State | see below |
| Issue | `#<number>` or `–` |
| Notes | `–`, the text the state requires, or a trace (in core `vault: F<n>.<m>`, the item's ID in the maintainer's design vault); `decide-at:` names a stage of the repository's list; a trace is provenance, never the only context (see "Issue body") |

| State | Meaning | Notes |
|---|---|---|
| `planned` | known, dependencies or questions remain | – |
| `ready` | every `after:` item is `done`, no open question, its context in the repository (see "Issue body") | – |
| `in-progress` | a branch or pull request exists | – |
| `done` | merged | – |
| `needs-clarification` | open questions block it | the questions and `decide-at: <stage>` |
| `deferred` | consciously outside the current scope | the return condition |
| `dropped` | no longer applies | the reason and, after a change request, its ID from `docs/requirements/changes.md` (for example `CR-003`; CI `Document IDs` checks it exists); after a withdrawal in the chat, the record line `Withdrawn by @<login> (on behalf of <name>): <reason>` (core ADR-0082) |

Horizons (and **Done**, see below): **Now** holds the current epic's row first, then its user stories and
tasks (issues only for the nearest one to three `ready` ones); **Next** the next
stages as epics; **Later** epics per area without user stories. Next and Later may
also hold user stories and tasks of their epics when they are already known – in
core, for example, the items of the next stage that already have issues, so the
router finds them; their issues are created when they become `ready`, unless they
exist or the maintainer asks for them earlier. Every FR that is
not `deprecated` appears in at least one item.

## Issue body

A `ready` item's context is in the repository (core ADR-0044): in its issue when it
has one, otherwise in what its row cites – an FR row (and its sources), an ADR, a
spec or a file in `docs/` or `specs/`. A `vault:` trace, a URL or a conversation is
never context. CI `Roadmap` fails on a `ready` row with Issue `–` whose FR is `–`
and whose Item and Notes cite no existing ADR file and no existing `docs/` or
`specs/` path; `af-roadmap` reads the bodies of issues. An item's issue body has
these sections, each with content:

```markdown
## Summary
What the item delivers, in one or two sentences.

## Context
Why it is needed and what it builds on, citing files in the repository.

## Scope
- [ ] each part of the work

## Decisions already made
ADR-NNNN (what it decides for this item), FR-NN.

## Open questions
None, or each question with `decide-at:`; an open question keeps the item `planned`.

## Acceptance
A checkable condition.

FR: FR-NN
After: US-NN
Roadmap: docs/roadmap.md (E<n>, #<epic issue>)
```

## Kinds of work (core ADR-0040, core ADR-0043)

| Kind | ID | Issue type | Parent issue | What it is |
|---|---|---|---|---|
| Epic | `E<n>` | Epic | – | a group of items of one stage or area; never worked on directly |
| User story | `US-<nn>` | User Story | its epic's issue (the current epic's in Now) | new behaviour a user sees, from an FR |
| Task | `T-<nn>` | Task | its epic's issue (the current epic's in Now) | other planned work: the P2 acceptance, the P3 derivation, a model change without an FR change, a spike, a chore, a defect deliberately left for later |
| Bug | none | Bug | none | a defect found by `af-triage`; its issue number is its ID, it has no row |

An issue's title is `<ID> <item>`. When the repository's owner has no issue type
of the needed name, the issue is created without a type and keeps that title.

**The current epic** is Now's first row. CI `Roadmap` requires exactly one epic
row in Now when Now holds user stories or tasks, and its state follows its items
(`dropped` and `deferred` items do not count):

| Items | Epic state |
|---|---|
| none has started | `planned` or `ready` |
| some are `in-progress` or `done`, not all `done` | `in-progress` |
| all `done` | `done` |
| withdrawn in the chat (core ADR-0082): the rest `dropped` | `dropped` (its `done` items stay) |

Its FR column is `–` or the FRs of its items; its Issue column is the epic's
issue. When the epic is `done` and the next one becomes current, the finished
epic's row and its items move, unchanged, to `## Done`, an optional fourth table
after Later with the same header that holds only `done` and `dropped` rows. Their
IDs stay (never reused), their FRs still count for coverage, and `After` may name
them. The next epic moves from Next into Now, followed by its items.

**P2 and P3 work** are tasks of their epics: for example `T-01 Accept prototype
v1 with the product owner` (af-prototype, P2) and `T-02 Derive the data model and
contract 0.x` (af-derive-model, P3).
