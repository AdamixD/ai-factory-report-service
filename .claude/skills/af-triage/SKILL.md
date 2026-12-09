---
name: af-triage
description: "Triage a bug report: reproduce it, decide whether a requirement is violated (a defect for the fix path) or missing (a requirements change), and hand over. Use when something does not work, is broken, gives a wrong result or a test fails."
---

# af-triage

A bug is either a **defect** – the code violates a requirement, an FR or an NFR,
that is not deprecated – or a **requirements change** – no requirement covers the
behaviour, or the requirement itself is what the reporter rejects (core FR-27,
core ADR-0034, core ADR-0040). Triage decides which, with evidence, before any code
changes. A defect takes the full path with a short defect spec and a regression
test that is **red** before the fix; core NFR-10 applies as to any change.

## Steps

1. **Ground.** Run `python3 scripts/factory_status.py --json --offline` for the
   profile and the branch. Read the report, the FR and NFR rows it touches in
   `docs/requirements/requirements.md` (and their ADRs and `SRC-NN@vN` sources),
   and the code or document that produces the behaviour. Done when you can name
   the candidate rows and their status, or say that none applies.
2. **Reproduce.** Make the behaviour observable with what already exists: a
   command or an existing test that shows it, or – when nothing in the
   repository runs it – the exact line of code or configuration that produces
   it (`file:line`, with the value). Done when you hold the evidence. Without
   evidence after reasonable attempts, stop: ask for the missing information
   ([references/defect-spec.md](references/defect-spec.md), "Not reproduced")
   and create nothing.
3. **Classify.**
   - **Defect**: an FR or NFR that is not `deprecated` requires different
     behaviour than the evidence shows (for example an English label where an NFR
     requires a Polish interface). Name the row and quote its acceptance
     criterion.
   - **Requirements change**: no requirement covers the behaviour, or the
     behaviour follows one the reporter disagrees with. A request for new
     behaviour framed as a bug belongs here.
   Done when the class is backed by the requirement's text or by the absence of
   one. When two rows conflict, say so: that is a requirements change.
4. **Choose the branch** (defect only): `fix/` from `develop`; `hotfix/` from
   `main` only when the defect is on `main` and the maintainer wants it fixed in
   production. A hotfix takes two branches and two pull requests, `develop` first:
   `fix/<N>-<slug>` (the hotfix plus a merge of `develop`) into `develop`, then
   `hotfix/<N>-<slug>` into `main` through `af-merge --hotfix` (core ADR-0006,
   core ADR-0065). Ask when the report does not say.
5. **Hand over** in the user's language:
   - defect: the grounded input for `/speckit-specify` from
     [references/defect-spec.md](references/defect-spec.md), filled in; the first
     task writes the regression test and sees it fail;
   - requirements change: the hand-over in the same reference, routed to
     `af-grilling` and `af-requirements` (and `af-roadmap` in a product).
   The issue (core ADR-0040): propose its title, body and type and create it only
   on the maintainer's yes – a defect with `gh issue create --type Bug` and no
   parent (a bug has no roadmap row; its issue number is its ID), a requirements
   change with `--type Task`. When the report already is an issue, change its
   type instead: `gh issue edit <n> --type Bug` or `--type Task`. When the owner
   has no type of that name, create the issue without `--type`, with its usual
   title (core ADR-0043). Never a `bug` or `documentation` label in place of the type,
   and a plain title without a `fix:` prefix. A defect in a part core owns (a managed
   file, a stack, the catalogue) goes to core: the same command with
   `--repo <owner>/ai-factory-core` (core `docs/runbooks/issue-types.md`, "Filing an
   issue"). A branch comes later from the `speckit-specify` hook.
   Done when the maintainer has the class, the evidence and the next skill.

## Gotchas

- Triage changes no code and no test file: the fix starts after specify, with
  the red regression test as its first task.
