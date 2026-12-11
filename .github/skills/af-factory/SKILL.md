---
name: af-factory
description: "Open a session with an analysis of the repository, GitHub and the worktrees and one to three recommendations, name the next skill or command from the repository state, and refuse a step whose gate is closed. Use at the start of every session, when asked what next or for the status, or when unsure which skill or path a request needs."
---

# af-factory

The router is a **dispatcher**: it reads the state, classifies the request, opens a
session with an analysis and one to three recommendations, names the path and the next
step, and holds the **gates** (core FR-59, core ADR-0033, core ADR-0099). The skills it
names do the work; the router hands over to them.

## Steps

1. **Read the state.** Run `python3 scripts/factory_status.py --json` from the
   repository root (add `--offline` when there is no network). It first fetches `origin`
   and fast-forwards a clean, checked-out `develop` (`sync`; it never touches another
   branch or a dirty tree, core ADR-0099). The keys, steps and gates are defined in
   [references/status.md](references/status.md). Done when you have `sync`, `work`,
   `branch`, `step`, `next` and `gates`; if the command fails, report its message and stop.
2. **Classify the request** with [references/paths.md](references/paths.md):
   one kind of work (feature, bug, requirements change, new material, spike,
   withdrawal, …). A plain "what next" (also the word "menu", the way back to the guided path,
   core ADR-0090), a greeting or a session start has no kind: the greeting of step 4 is the answer. "Withdraw", "cancel" or "drop" a Jira ticket, an issue or a
   roadmap row is a **withdrawal** (core FR-51, core ADR-0082): follow
   [references/withdrawal.md](references/withdrawal.md). "Check Jira" is the bot's run now
   (core FR-57): `python3 scripts/tracker_read.py check` dispatches `tracker-sync` (mode `full`,
   `develop`) for a person with write access, waits and prints its report; show it, alarms first.
   A Jira key (`AF-12`) names work through its Ref: `python3 scripts/tracker_read.py ref AF-12`
   (exit 0 registered: the issue `#N` or row it prints, in this repository or another; 3 not
   platform work; 2 not read – no `JIRA_READ_TOKEN` or Jira down: use the `intake` issue whose body
   holds `<!-- jira:start AF-12 -->` and say the registration was not checked). Agents only read
   Jira (core ADR-0078). A request whose kind differs from the state (a bug reported on a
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
4. **Answer** in the user's language, in one of three shapes (core FR-59, core ADR-0099,
   `GR-CHAT-001`):
   - **The greeting** – a session start, a greeting or a plain "what next":
     1. *The analysis*: only what changed or needs attention, never the whole state.
        Alarms first: the alarms of the latest `tracker-sync` run (`github.tracker.alarms`,
        the first entries of `next`; a person must act, core ADR-0081, core FR-57), a red
        `develop` (`github.develop`; unknown is never green),
        withdrawn issues someone reopened (`github.reopened`, core ADR-0082: the work stays
        withdrawn), failing checks of an open pull request, then the bot's warnings
        (`github.tracker.warnings`). Then the sync (`sync`: `develop` fast-forwarded, not
        moved and why, a failed fetch), the work in progress (`work`: worktrees with changes,
        branches behind `develop`, open pull requests and their checks, the clean-up list
        from `scripts/clean_merged.py`), the step of the current work when there is one
        (task progress, review round), open bugs, deferred findings, decisions waiting for
        the maintainer, closed gates and what opens them, GitHub unavailable and what was not
        checked.
     2. *One to three recommendations*, each with its reason in one line, the recommended
        one first; an alarm is always first: a tracker alarm, a red `develop`
        (`github.develop.checks` `failure`, an alarm entry of `next`), a reopened withdrawn
        issue, failing checks of an open pull request (`work.pull_requests`), a bug whose
        title or body marks it P0 or P1 (read the open bugs with the command `next` names). The candidates and their order are yours to
        judge from the state (core ADR-0033): the step `next` names, said as work ("grill
        US-02, the first ready item" rather than a skill name alone), a bug, a pending
        decision, finishing, merging or cleaning up work in progress.
     3. *"Add your own"* as the last option. Ask it as one question (`GR-CHAT-004`): the
        tool's question interface when it has one, else numbered options answered by number;
        several may be chosen.
     4. No stage and no epic unless the maintainer asks for them or a closed gate blocks
        on them (a gate with `blocks: stage`, `issue-parent-mismatch`, `not-in-roadmap`).
        Name items, pull requests and decisions, not branches: the maintainer does not
        handle branches; name the checkout only when it blocks (a dirty `develop`).
   - **A concrete first request** – the first message already names work: one line of
     state (the sync and anything that blocks this work), then that work's path (steps 3
     and 5), with no menu.
   - **A question about the state** ("where am I", "status?", "which stage"): answer it
     with the facts asked for – the stage (a product's P0a–P5, core's KM2–KM5), the epic,
     the step, the task progress or the review round – and the next step from `next`.
   In every shape:
   - show Spec Kit commands the way this agent invokes them, for example `/speckit-plan`;
   - core on `develop` with GitHub available: an open issue that no roadmap item
     names and that is not a Bug, a deferred-findings issue or the Task of a
     withdrawal's roadmap pull request (`Record the withdrawal of …`, core ADR-0082)
     goes to `af-roadmap` (core ADR-0044: core's work is planned in its roadmap);
   - a `github.tracker` with a run but `alarms: null` means unknown, never none – name its
     `reason`;
   - a branch whose issue is withdrawn (step `withdrawn`, gates `withdrawn` and
     `withdrawn-merge`): stop the work there and say who withdrew it and why;
   - open bugs (`github.open_bugs`) and open deferred review findings
     (`github.open_deferred`, issues titled "Deferred review findings of #…"): the
     maintainer decides which goes first; the findings are due at the next stage move, in
     a product and in core (gate `deferred-findings`, core ADR-0054, core ADR-0059); never
     offer the current epic itself as work (core ADR-0040: an epic is worked on through
     its items);
   - decisions waiting for the maintainer (`decisions`: ADRs and requirement rows still
     `proposed`): name them with the skill that records the answer (`af-adr`,
     `af-requirements`); they never block (core ADR-0069);
   - a product without `docs/product.md`: name its backfill (product-level `af-grilling`,
     a small `docs/` pull request).
   Done when the maintainer has one decision to make.
5. **Hand over.** On the maintainer's choice, load the skill of the chosen work and
   follow it; with several chosen, start the first and name the others as what comes
   after it. The router's part ends there.
   An item to build or fix, once its grilling settled it, is started with `af-orchestrate`: it runs in a background worker in its own worktree (core ADR-0100).

## Gotchas

- The state is the repository, never the chat history: re-run the command after
  each finished step instead of reasoning from memory.
- `python3 scripts/factory_status.py --brief` prints the analysis facts as text (the session
  start reads it); `--json` holds the same facts and more.
- Clarify and analyze leave no file. When `next` names them, ask whether they ran
  in this feature before moving on.
- Creating issues, branches, commits, pushes and merges belong to the named
  skills and need the maintainer's yes there.
- A direct request for a pull request may go to `af-pr`: its own review gate runs
  `af-code-review` first when no round covers HEAD, so the gate holds either way.
