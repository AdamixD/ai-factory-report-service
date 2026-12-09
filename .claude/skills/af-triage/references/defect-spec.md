# Hand-over formats

## Defect: grounded input for `/speckit-specify`

The defect takes the full path (core NFR-10) with the standard spec template; this
input maps the defect onto it, so the spec stays short and clarify asks nothing
already answered. Fill every line; write `unknown` only for the cause.

```markdown
Issue #<n> (type fix | hotfix): <one-line title>. Defect of <FR-NN or NFR-NN>.
Cited: <FR-NN or NFR-NN>, <ADR-NNNN if one applies>, SRC-NN@vN §<section> if the row cites it.

Reproduction (→ User Story 1, acceptance scenario):
- Given <state, data>, when <action or command>, then <actual behaviour>.
- Evidence: <command and its output | test name and failure | file:line>.

Expected (→ Functional Requirement FR-001): <the behaviour FR-NN or NFR-NN requires, in its words>.

Cause (→ Assumptions): <file:line and why | unknown, to find in plan>.

Regression test (→ Success Criterion SC-001): <test file and case> fails on the
current code and passes after the fix.

Clarifications (→ ## Clarifications):
- Q: Is this a defect or a requirements change? → A: Defect: <FR-NN or NFR-NN> requires <…>; the code does <…>.
- Q: fix or hotfix? → A: <fix: develop | hotfix: present on main, the maintainer wants it in production>.

Scope: only what restores <FR-NN or NFR-NN>; anything else is a follow-up issue.
Tasks: T001 writes the regression test and records that it fails (red); the fix
comes after it.
```

On a `hotfix/` branch (from `main`) the change reaches `develop` first and then
`main`: two branches, two pull requests (core ADR-0006, core ADR-0065). The work,
the spec and the review record stay on `hotfix/<N>-<slug>`, which never takes
`develop`; `fix/<N>-<slug>` (the hotfix plus a merge of `develop`) goes into `develop`
first; then `hotfix/<N>-<slug>` goes into `main` through `af-merge --hotfix`.

## Requirements change: hand-over

No `fix/` branch. Hand over to the requirements path with:

- the observed behaviour and the evidence (as in Reproduction above);
- why no requirement covers it, or which FR or NFR states the behaviour the reporter rejects;
- the question for the product owner, worded as a decision (what should happen
  instead);
- the path: `af-grilling` at product level (core: feature level) → `af-requirements`
  (a change request `CR-NNN` when the requirements are already baselined) →
  `af-roadmap` in a product. The fix is implemented later as a feature of the
  new or changed FR.

## Not reproduced: request

Ask for what is missing, as a short list: the steps, the data or file used, the
expected and the actual result (an error message, a screenshot), the environment
(branch or version, browser, operating system), and how often it happens.
