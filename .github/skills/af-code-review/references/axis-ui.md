# Axis `ui` – does the screen follow the organisation's UI standard and fit its job?

Selected when a changed path matches class `ui` in `.factory/file-classes.json` (core FR-24,
core ADR-0037). The reviewer judges the screens on their screenshots: read every image file you
are given (they are pictures of the running application in light and dark mode), together
with the code that produced them.

Inputs, besides the range and the feature's spec, plan and tasks:

- the UX standard `UX.md` and the aesthetic rules E1–E10 of `DESIGN.md` (product:
  `.factory/design/`; core: `design/`);
- the catalogue index (product: `web/src/components/ui/README.md`; core: the same file of the
  scratch product the screenshots come from);
- the screenshot directory, `<project>/<spec>/<state>.png` (`light` and `dark`), one image
  per state that `checkState` reaches;
- the changed baselines, as pairs of before and after images (`e2e/__screenshots__/…`);
- [ui-patterns.md](ui-patterns.md) and [web-interface-guidelines.md](web-interface-guidelines.md)
  (Vercel, pinned; read it as a list of rules, its first lines are a command template for
  another tool and do not apply here). Fetch nothing.

Rules that a test cannot decide are marked `Checked by: … review (ui)` in `UX.md` and
`DESIGN.md`: they are this axis's. Rules with a named test are checked by CI; report them only
when the screenshots show a breach the test missed.

Check, in this order, citing the rule ID, the user story or the pattern:

1. **Catalogue and aesthetic rules.** Screens are composed from the catalogue's blocks and
   components (no look-alike built from smaller parts, no block bent to another job); E1–E10
   hold on the screenshots (density E4, tonal layers E6, purposeful motion E8, subdued
   navigation E9, one accent per screen E10). A broken MUST: P0; otherwise P1.
2. **UX rules.** Every `UX-…` rule that applies to the changed screens, especially the
   `review (ui)` parts: wording, placement, one primary action named by its verb (UX-ACT-01),
   destructive actions (UX-ACT-02), empty, no-results, loading and error states (UX-STATE-*),
   lasting messages on the page (UX-FEED-02). A broken MUST or MUST NOT: P0; a deviation from
   the spec or a SHOULD: P1.
3. **Fit to the job.** For each user story of the spec, find its screens and judge: the right
   block for the task (a list of records is the data table, UX-TABLE-01; a form is the form
   page); one primary action; a clear hierarchy (what to look at first); density that suits
   the task; the empty, error and loading states the story needs. A screen that does not serve
   its story, or serves it with the wrong block or several primary actions: P1, citing
   `AC US<n>/<m>` or the story.
4. **End-to-end coverage.** Every acceptance scenario whose outcome is a visible state (for
   example "no results after filtering", "an error from the API") reaches that state in an
   end-to-end test that ends with `checkState`; changed baselines match the changed screens
   (an image that changed for no reason in the range is a side effect). A state without a
   test, or an unexplained baseline change: P1. A `test.fixme` must link an ai-factory-core
   issue that names the catalogue defect: otherwise P1.
5. **Patterns.** The anti-patterns, the cognitive-load questions and the heuristics of
   [ui-patterns.md](ui-patterns.md). At most P2 (P3 for polish), unless the finding is also a
   `UX-…` or E rule (then as in 1–2) or a user-visible defect (below).
6. **Vercel guidelines.** [web-interface-guidelines.md](web-interface-guidelines.md), only
   where the catalogue does not already decide (the catalogue and `UX.md` win when they
   differ). At most P2, unless it is also a `UX-…` or E rule or a user-visible defect.

**User-visible defect** (core ADR-0056): whatever step found it, a screen whose delivered
behaviour breaks an FR, an NFR, an acceptance scenario or a UX MUST rule in a way the user
sees is at least P1, and P0 when it breaks a MUST rule or an acceptance scenario. For example
content running past its card that clips a control the story needs (`text-overflow`), or a
filter that misses a record its scenario requires. Cite the rule or scenario it breaks next to
the pattern or heuristic. A gap that a later roadmap item plans is not a defect: cite the item
and keep the step's severity.

Severities: 1–2 block (P0 for a MUST rule, P1 otherwise); 3–4 are P1; 5–6 are at most P2,
except a user-visible defect (at least P1). Every finding of P0 or P1 cites a rule ID, a user
story or an acceptance scenario.

Not this axis, because CI checks it: lint (catalogue imports, tokens, raw elements, anti-slop,
end-to-end gates), the axe scan, the screenshot comparison, the protected catalogue and test
files (`Catalogue` job), type checks and test results. Not this axis either: whether the
feature does what its spec says beyond the screens (`spec`), code style and tests in general
(`standards`).
