# Axis `spec` – does the change do what was decided?

Inputs: the range, and `spec.md`, `plan.md`, `tasks.md` of the feature (full
path) or the pull request description (lean path). Read the diff with
`git diff <range>` and individual files with `git show HEAD:<path>`.

Check, citing the ID in each finding:

1. **Tasks.** Every task marked done in `tasks.md` is visible in the diff.
   Scope creep (core ADR-0071): behaviour that no FR, acceptance scenario or
   clarification of the spec asks for is P1 (`I`); a file or a task that
   `plan.md` or `tasks.md` does not name but that serves the spec is P3 (cite
   the plan or `tasks.md`).
2. **Acceptance scenarios.** Each acceptance scenario of the spec has a test in
   the diff or a recorded manual check (for example an eval result in the spec
   directory). A scenario with neither: P1, cite `AC US<n>/<m>`.
3. **Functional requirements and clarifications.** Each `FR-NNN` of the spec
   and each answer under `## Clarifications` is honoured by the diff. A
   contradiction of an acceptance criterion or a clarification: P0.
4. **Cited IDs exist and are current.** Every FR, NFR, CR and ADR cited in the
   spec, plan, description and changed `docs/` exists: requirements in
   `docs/requirements/requirements.md` (Status column), change requests in
   `docs/requirements/changes.md`, ADRs in `docs/adr/` (frontmatter `status`).
   An ID that does not exist: P0 (`III`). A citation of a `deprecated`
   requirement or a `superseded` or `rejected` ADR as current: P1.
5. **Living docs.** Behaviour, structure or process that changed is described in
   `docs/` in the same change (`II`): the files the plan names, and any
   `docs/` file that now states something false. Missing: P1, cite `II`.
6. **New IDs.** A new requirement or ADR is `proposed` (an agent never accepts
   one) and has the next free ID; its index row is at the end of the table.
7. **Lean path.** The description's IDs and decisions match the diff; the diff
   touches only `docs/` (in core also the root `CHANGELOG.md`, core NFR-10).

Not this axis: code style and rules (`standards`), contract compatibility
(`contract`), data model consistency (`data`).
