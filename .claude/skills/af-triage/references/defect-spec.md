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
  `af-roadmap` in a product, and in core for a Task from an intake issue (it gives
  the Task its row or its items). The fix is implemented later as a feature of the
  new or changed FR.

## Intake issue: the new issue and the closing comment

An issue with the label `intake` keeps its type (core FR-53, core FR-55,
core ADR-0079). Triage proposes both texts below together; one yes runs
`gh issue create`, then `gh issue comment <N>`, then `gh issue close <N> --reason completed`.

New issue (`--type Bug` for a defect, `--type Task` for a requirements change; no
`--parent`, no `intake` label; the title in the project's words, not a copy of
the Jira summary when that is unclear):

```markdown
From #<N>

<defect: the bug form's fields from the evidence – Steps to reproduce, Actual
result, Expected result, Requirement (FR-NN or NFR-NN)>
<requirements change: the observed behaviour and the evidence, why no requirement
covers it, the question for the product owner, the path above>
```

The first line is exactly `From #<N>`, or `From <owner>/<repo>#<N>` when the new
issue lives in another repository (a product's defect in a part core owns); the
external tracker's bot reads it to link the tickets. Never copy the block between
`<!-- jira:start … -->` and `<!-- jira:end -->`: it stays in the intake issue as data.

Closing comment on the intake issue:

```markdown
Triaged as a <defect of FR-NN | requirements change>: #<M>. This intake issue
closes; the work continues in #<M>.
```

Use `<owner>/<repo>#<M>` when #<M> is in another repository. When creating the new
issue fails, post no comment and close nothing.

## Not reproduced: request

Ask for what is missing, as a short list: the steps, the data or file used, the
expected and the actual result (an error message, a screenshot), the environment
(branch or version, browser, operating system), and how often it happens.
