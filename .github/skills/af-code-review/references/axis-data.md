# Axis `data` – is the data model consistent with the domain?

Selected when a changed path matches class `data` in
`.factory/file-classes.json` (`docs/data-model.md`, `docs/domain-model.md`,
`docs/generated/schema.sql`, `docs/generated/data-model/**` and the globs a stack adds,
such as migrations).
Inputs: the range and the feature's spec, plan and tasks (or the description).

Read `docs/domain-model.md`, `docs/GLOSSARY.md`, the requirements the spec
cites, and each changed data file at the merge base and at HEAD.

Check, citing the ID:

1. **Traceability.** Every entity and attribute of the data model traces to the
   domain model, a glossary term or an FR. An entity or attribute with no trace:
   P1. A contradiction of the domain model (a cardinality, an invariant, a
   lifecycle state, a unit or precision that differs): P0 when an FR or accepted
   ADR fixes it, P1 otherwise; cite that FR or ADR.
2. **Keys and relations.** Every entity has a key; foreign keys and
   cardinalities match the domain model's relations; nullability matches what
   the domain says is required.
3. **Naming.** Names follow the glossary terms (English, singular entities);
   a synonym for a glossary term: P2.
4. **Data classes.** Every column that identifies a person has Class `personal`,
   one of a special category (GDPR art. 9) `special`, a business secret
   `confidential`, and a column of several lists each (`personal, confidential`;
   `af-derive-model`'s `references/data-model-format.md`, core ADR-0093): an
   unmarked or wrongly marked column, or a missing class of several, P1.
5. **Change safety** (core ADR-0039). A change of an existing column, type, key or
   relationship goes through the logical model: `docs/data-model.md` changes, the
   contract and its version follow, and `docs/generated/schema.sql` is regenerated,
   never edited by hand (CI `Data model` catches only an outdated file). From P4, the
   plan names the migration, also for a change of only a comment (a definition, a
   logical name or a class; core ADR-0093); a narrowing change (a shorter length, a lower precision,
   a smaller range, `text` to `enum`) names the one-off check of the rows that would
   not fit and their conversion; a type change of data in production runs as
   expand/contract steps, each reversible until the old column is dropped in a later
   release. Missing: P1. Stack rules (the generated `af-*` rules with data paths, or
   `.factory/policies.md` without them) add the
   stack's specifics.
6. **Both sides.** When only one of `docs/domain-model.md` and
   `docs/data-model.md` changed, check the other still agrees.
7. **Conceptual rules no check covers** (core ADR-0038; format in `af-grilling`'s
   `references/domain-model-format.md`): every table's `Concept:` names a concept of
   the domain model or `relationship <phrase>`; definitions equal the GLOSSARY's
   meanings in both models; every business rule `BR-NN` is cited by a `check:`, a
   `rule:` or an Origin; every relationship has both phrases and both cardinalities;
   names follow the abbreviation list of the data model convention (GR-DATA-005). A
   missing concept or a definition that differs: P1; an uncited rule: P2.
8. **Data model guardrails** (GR-DATA, `.factory/policies.md`; core ADR-0068). CI
   `Data model` and `Contract` guarantee GR-DATA-001…013: cite the ID of a finding
   the lint would have caught (P0). Judge the SHOULDs no check covers: a quantity
   without its unit or an amount without its currency (GR-DATA-014), a column whose
   Class misses personal, special or confidential data (GR-DATA-015), a real value
   in an example, a fixture or the `data-model:` block of a public repository
   (GR-DATA-016), a change of a released model not done by expand/contract
   (GR-DATA-017), binary content over about one megabyte kept in the row
   (GR-DATA-018): P2 each, P1 when it loses data or exposes it. A table the contract
   exposes without `Exposed: yes`, or a contract identifier that is not the table's
   public identifier: P1 (GR-DATA-010, GR-DATA-013).

Not this axis: API shape (`contract`), whether the spec asked for the change
(`spec`).
