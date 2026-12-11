<!--
Sync Impact Report
- Version: 1.1.0 (written by `factory init` from the ai-factory-core preset
  `ai-factory-base` 0.1.2; 1.1.0 adds the stage exception of VI)
- Amend with /speckit-constitution in a pull request; core's later changes arrive
  in the preset's `constitution-template` and are applied the same way.
-->
# [PROJECT_NAME] Constitution

## Core Principles

### I. Spec-Driven
Every change goes through Spec Kit, every step: specify, clarify, plan, tasks,
analyze, implement, on a branch `<type>/<issue>-<slug>` from `develop`; the spec
directory `specs/<issue>-<slug>/` holds `spec.md`, `plan.md` and `tasks.md`. A
pull request that changes only `docs/` takes the lean path: issue, branch and a
pull request whose description is the record. Every new spec names the sources it
relies on in its `## Sources` section. CI `Spec artefacts` enforces both.

### II. Specs Are History, `docs/` Is the Living State
`specs/<feature>/` is an immutable record of how a change was decided and built.
The current truth lives in `docs/` (product, tech, structure, domain model, data
model, roadmap, requirements, ADRs) and MUST be updated in the same pull request
as the change it describes.

### III. Stable Identifiers
Requirements (`FR-NN`, `NFR-NN`), decisions (`ADR-NNNN`), source materials
(`SRC-NN`) and roadmap items (`E<n>`, `US-NN`) have IDs that are never reused. A
changed requirement gets a new row and the old one becomes `deprecated (→ ID)`.
Specs, commits and pull requests cite IDs instead of paraphrasing. CI `Document
IDs` rejects duplicates.

### IV. Sources Are Evidence
Source materials from the product owner live in `docs/sources/SRC-NN-<slug>/vN/`
and are written only by the `af-intake` skill: the original byte for byte with
its SHA-256 and a readable `content.md` in the original's language, never
translated or corrected. Derived artefacts cite them as `SRC-NN@vN §<section>`.
CI `Sources` checks hashes, registration and citations.

### V. Stages and Gates
`docs/roadmap.md` names the current stage, its gate and the planned items; it
changes only through the `af-roadmap` skill. A stage ends at its gate (for
example the product owner's acceptance of the prototype). A new requirement gets
a roadmap item in the same pull request. CI `Roadmap` checks the plan.

### VI. One API Canon
`contracts/openapi.yaml` is the only canonical description of the product's API.
A feature drafts its changes in `specs/<feature>/contracts/`; the pull request
that changes such a draft updates `contracts/openapi.yaml` too. No OpenAPI
document exists anywhere else, and the canon stays valid and self-contained (no
remote `$ref`). CI `Contract` enforces it (ai-factory-core NFR-09). Stage
exception: before P3 there is no contract – the prototype of P1 and P2 runs on
mocks, which are not a contract; the first canon is derived at P3 from the data
model (`af-derive-model`). A product without a user interface starts with the
contract.

### VII. Core-Managed and Local Layers
The process, skills, rules, checks and workflows come from ai-factory-core.
Generated and managed files – for Claude Code `CLAUDE.md`, `.claude/rules/af-*`,
`.claude/skills/af-*`, `.claude/agents/af-*`, `.claude/skills/speckit-*`; for GitHub
Copilot `.github/skills/af-*`, `.github/agents/af-*`, `.github/hooks/af-*`,
`.github/instructions/af-*`, `.github/skills/speckit-*`; and `.specify/` except this
file, `.github/workflows/`, `scripts/` – change only through core; the product
customises only its local layer (`.factory/local/`). A guardrail with severity
`must` is enforced by a CI check; a rule that cannot be checked is guidance.

### VIII. Decisions Recorded, English, Attributed, Reviewable
Architecturally significant decisions are ADRs in `docs/adr/` (MADR 4.0, the
`af-adr` skill); a new ADR is `proposed` and only the owner changes its status.
What the repository writes is in English; data in another language keeps its
language: `docs/sources/**`, UI translations and verbatim quotes of people. Commits and
pull request titles follow Conventional Commits with the issue number
(`feat: #12 …`); changes made with an AI agent carry `Co-Authored-By`. All
changes reach `develop` and `main` through pull requests merged by the merge
train (`af-merge`); nobody pushes to them directly.

## Quality Gates
A pull request is mergeable when product CI is green – the common checks and
the workflow of every stack (for `react`: lint with import boundaries, design
tokens and licences, typecheck, unit tests, build, end-to-end tests with the axe
scan) – when `docs/` reflects the change, and when the review covers standards,
spec conformance and, for user interfaces, the UI review.

## Governance
This constitution overrides other practices in this repository. Amendments are
made by pull request with `/speckit-constitution`, with an ADR when the change is
architecturally significant, and bump the version: MAJOR for removed or redefined
principles, MINOR for new principles or sections, PATCH for wording. Changes from
ai-factory-core arrive in the `ai-factory-base` preset's `constitution-template`
and are applied the same way. Reviewers verify compliance on every pull request.

**Version**: 1.1.0 | **Ratified**: [RATIFICATION_DATE] | **Last Amended**: [LAST_AMENDED_DATE]
