---
name: af-factory
description: "Name the stage, the current step and the next skill or command from the repository state, and refuse a step whose gate is closed. Use at the start of every session, when asked what next or for the status, or when unsure which skill or path a request needs."
---

# af-factory

The router is a **dispatcher**: it reads the state, classifies the request, names
the path and the next step, and holds the **gates** (core FR-04, core ADR-0033). The skills
it names do the work; the router hands over to them.

## Steps

1. **Read the state.** Run `python3 scripts/factory_status.py --json` from the
   repository root (add `--offline` when there is no network). The keys, steps and
   gates are defined in [references/status.md](references/status.md). Done when
   you have `profile`, `stage`, `branch`, `step`, `next` and `gates`; if the
   command fails, report its message and stop.
2. **Classify the request** with [references/paths.md](references/paths.md):
   one kind of work (feature, bug, requirements change, new material, spike, …).
   A plain "what next" or a session start has no kind: the state's `next` is the
   answer. A request whose kind differs from the state (a bug reported on a
   feature branch, new material during implementation) gets its own path; say
   what happens to the work in progress (finish, commit, or park it on its
   branch). Done when the request has exactly one kind, or you asked the one
   question that decides it.
3. **Hold the gates.** A gate in `gates` whose `blocks` matches what the request
   needs (`new-work`, `specify`, `pr`, `merge`, `stage` – moving a product's
   stage) is closed: refuse that step, give the gate's reason and name the step
   that opens it. Judge these yourself:
   - `speckit-specify` while feature or product decisions are still open (no
     grounded input from `af-grilling` in this session or the issue) → grilling
     first (core ADR-0012);
   - a feature that no roadmap item names (before its branch exists, so
     `not-in-roadmap` cannot show it yet) → `af-roadmap` first, and the
     requirements path when no FR covers it;
   - a "bug" that asks for new behaviour → `af-triage` decides, not the branch
     name.
   Done when every closed gate on the request's path is named with its reason.
4. **Answer** in the user's language:
   - where things stand: the stage (a product's P0a–P5, core's KM2–KM5), the
     current epic, the branch and the step,
     the task progress or review round when there is one;
   - the next skill or command and why, from `next` (show Spec Kit commands the
     way this agent invokes them, for example `/speckit-plan`);
   - closed gates and what opens them;
   - core on `develop` with GitHub available: an open issue that no roadmap item
     names and that is not a Bug or a deferred-findings issue goes to `af-roadmap`
     (core ADR-0044: core's work is planned in its roadmap);
   - open bugs (`github.open_bugs`) and open deferred review findings
     (`github.open_deferred`, issues titled "Deferred review findings of #…"): name
     them beside the next work and let the maintainer decide which goes first; the
     findings are due at the next stage move, in a product and in core (gate
     `deferred-findings`, core ADR-0054, core ADR-0059); never offer the current
     epic itself as work (core ADR-0040: an epic is worked on through its items);
   - decisions waiting for the maintainer (`decisions`: ADRs and requirement
     rows still `proposed`): name them beside the next work with the skill that
     records the answer (`af-adr`, `af-requirements`); they never block
     (core ADR-0069);
   - a product without `docs/product.md`: name its backfill (product-level
     `af-grilling`, a small `docs/` pull request) beside the next work;
   - GitHub unavailable: say so and what was not checked (pull request, CI).
   Done when the user has one next step to take.
5. **Hand over.** Offer to start the named skill. On a yes, load that skill and
   follow it; the router's part ends there.

## Gotchas

- The state is the repository, never the chat history: re-run the command after
  each finished step instead of reasoning from memory.
- Clarify and analyze leave no file. When `next` names them, ask whether they ran
  in this feature before moving on.
- Creating issues, branches, commits, pushes and merges belong to the named
  skills and need the maintainer's yes there.
- A direct request for a pull request may go to `af-pr`: its own review gate runs
  `af-code-review` first when no round covers HEAD, so the gate holds either way.
