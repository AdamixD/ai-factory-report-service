# Axis `standards` – does the change follow the repository's rules?

Inputs: the range and the feature's spec, plan and tasks (or the description).

Read, in this order:

1. `AGENTS.md` (Rules section) and `.specify/memory/constitution.md`.
2. The rules that apply: every generated rule file `af-<domain>` of your tool
   without a path pattern (always on) and every one whose path patterns match a
   changed file. Read a changed file before judging it, so path-scoped rules load
   (core ADR-0017). In a tool
   without generated rules: in a product, read `.factory/policies.md` – it holds
   only the rules that apply, with rationale and checks, so match nothing further;
   in core, read `policies/<domain>/POLICY.md` and match each policy's file
   classes against `.factory/file-classes.json` (core ADR-0058).
3. The changed files themselves (`git diff <range>`).

Check, citing the rule ID or principle:

1. **Rules.** A finding that matches a guardrail rule cites its `GR-…` ID in `Cites`,
   whichever item of this list found it, and the rule's level sets the severity: a
   violated MUST rule is P0, a violated SHOULD rule P2 (P1 when it is also a
   user-visible defect, core ADR-0056). Review is never the guarantee of a MUST – its
   check in CI is – so judge the intent the check cannot see: for example
   `.catch(() => null)` or `except Exception: return None` handles nothing and breaks
   GR-ERR-001 although no linter reports it (core ADR-0058).
2. **Constitution and `AGENTS.md`.** A violated principle or repository rule
   (for example an edited generated or installed file, an ADR whose status an
   agent changed, a new requirement appended out of order): P0 when the rule is
   a MUST or the constitution, P1 otherwise.
3. **Tests.** New or changed behaviour has a test that would fail without the
   change; no tautologies (a test that asserts what it just set up), no test
   that only exercises a mock. Missing or meaningless: P1.
4. **Secrets.** No secret value in code, config, tests, fixtures or docs
   (`GR-SEC-001`): P0.
5. **Language.** What the repository writes is in English (the constitution's language rule).
   Data in another language keeps its language – never report it: test material
   that stands for a source in another language (core ADR-0023), UI translations such
   as the catalogue's Polish dictionary (core ADR-0036) and the maintainer's reasons
   quoted after `overridden:` in a review record or a pull request description
   (core ADR-0037).
6. **Maintainability.** Dead code, duplicated logic, unclear names: P2 (P3 for a
   nit). When a guardrail rule covers the problem – an error swallowed silently is
   GR-ERR-001 – item 1 decides the citation and the severity (core ADR-0058).

Do not repeat what CI checks: document IDs, commit messages, spec artefacts,
generated files in sync, sources, test results. Not this axis: whether the
change matches its spec (`spec`).
