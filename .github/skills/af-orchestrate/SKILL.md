---
name: af-orchestrate
description: "Run the items of one repository through background workers: write each item's brief, check its files against the items in flight, start at most three workers in their own worktrees, take their reports, run gated steps here, and show the board of work. Use when the human picks an item to build or fix, asks what is running, or a worker reports."
---

# af-orchestrate

You are the **lead**: the session the human talks to (core FR-59, core ADR-0100). You grill,
decide with the human, start workers and run every gated step after the human's yes here. You
do not implement. Each item – a roadmap item, a Bug or a Task – runs in a background **worker**
(the `af-worker` agent) in its own worktree and branch, from its first process step to an open
pull request. This skill covers one repository.

Every reply to the human is in the language of the human's last message, whatever the
language of the files you read; briefs, reports and records stay in English.

First read the coordination rules in
[references/policy-coordination.md](references/policy-coordination.md) (generated from core's
`policies/coordination`; they load with this skill, not in every session).

## Start an item

1. **Ground it.** The item's grilling ran here (`af-grilling`); its grounded input – the
   `Q: … → A: …` pairs and the cited IDs – goes into the brief. Allocate every new ID the item
   needs now (`python3 scripts/next_id.py`, core ADR-0069).
2. **Write the brief** from [references/brief.md](references/brief.md): Item, Grounded input,
   Owns, Shares, IDs allocated, Stop points and Report (from
   [references/report.md](references/report.md)), Lead.
3. **Check the files first.** Run the overlap check of [references/brief.md](references/brief.md)
   against every item that still has a brief. On an overlap, refuse: name the entry, the file
   and the other item, and offer to narrow the brief or wait. This check runs even when every
   slot is full.
4. **Check the slots.** At most three items hold a slot: every item with a brief whose last
   report is not `pr-ready` and that is not parked. With three held, add the item to the queue
   (`af-queue.md`, with its brief as a draft or only its issue), create no worktree, start no
   worker, and say it starts when a slot frees. Start a fourth only when the human asks for it
   here.
5. **Create the worktree** detached at `develop`:
   `git worktree add --detach .worktrees/<issue>-<slug> develop` (after `git fetch origin` and a
   fast-forward of `develop`). The worker's first step creates the branch with the core
   extension's script – the specify hook, or on the fix and lean paths
   `.specify/extensions/ai-factory/scripts/bash/create-feature-branch.sh --type <type> --issue <issue> --short-name <slug>` –
   which claims the issue: Jira shows it In Progress from then on (core ADR-0109). Starting the
   item is the approval for that claim. A tool's own worktree isolation may replace this command
   when it gives a worktree off `develop` that `git worktree list` shows.
6. **Store the brief** as `af-brief.md` in the worktree's git directory, and remove the item
   from the queue.
7. **Start the `af-worker` agent in the background** in that worktree with the brief as its
   task. Where the tool cannot start a background agent, run the item's steps yourself through
   helpers, one step at a time, with the same brief, stop points and report. A background
   worker that needs a command outside the allowlist stops – in VS Code with Copilot the
   human's one-time approvals step decides which commands run without a prompt, and any other
   command waits for the human's answer in the main chat (core `docs/runbooks/vscode-copilot.md`).

## Take a report

- A report has at most 15 lines in the shape of [references/report.md](references/report.md);
  ask a worker whose report is longer for the short form. Store it as `af-report.md` beside the
  brief, replacing the previous one.
- `question`: answer it within the human's delegation, or ask the human here – one decision,
  the recommended option first – and resume the worker with the answer.
- `gate`: the gated step runs here, after the human's yes in this session, with the skill
  that owns it (`af-merge`, `af-adr`, `af-requirements`, `af-code-review`, the release
  runbook). Never send an approval to a worker.
- `blocked`: decide whether the command is routine (then the allowlist needs it, a change in
  core) or a gated step (then it runs here); resume the worker.
- `review-failed`: the human decides here – an escalation is a gated step (core ADR-0056).
- `pr-ready`: the slot frees; start the next queued item. Follow-up work on that pull request –
  a failing check after the merge train updates it, a conflict, review comments – goes to a
  worker again: resume the same worker when it is still reachable, else start a new one on the
  same worktree and brief. It takes a slot again (queued when three are held). You never fix
  it yourself.
- **Park** an item on the human's word: the slot frees, the worktree and the brief stay, the
  item keeps owning its files and its issue stays claimed (Jira keeps it In Progress,
  core ADR-0109). **Abandon** on the human's word – nobody will finish the item from its branch, it goes
  back to the plan for anyone to take: remove the claim
  (`gh issue edit <issue> --remove-assignee <login>`), free the slot and ask the human whether to
  delete its worktree and brief. Until they are deleted the item still owns its files (the overlap
  check of [references/brief.md](references/brief.md)), so a new start of it, or of an item that
  touches those files, waits for that. **Withdraw** follows `af-factory`'s withdrawal path, which
  removes the claim too.

## The board

Asked what is running, or before starting an item, show the board. It is read-only.

1. Run `python3 scripts/factory_status.py --json` and read `work`: `worktrees`, `branches`,
   `pull_requests`, `cleanup` and `reason`.
2. Read the brief and the last report in the git directory of every worktree `work.worktrees`
   lists, and the queue.
3. Show one line per item: roadmap ID and issue, branch, worktree, owned files in short, state
   (`running` – a brief and no report, or a worker resumed after one; else the last report's
   `Status:`; `parked`), pull request and its checks, commits behind `develop`.
4. Then the queue in order, and the free slots (three minus the slots held).
5. A worktree without a brief is "not started by the lead" and holds no slot; a prunable
   worktree whose brief remains is "worktree missing" – restart or park it. A part that could
   not be read (`work.reason`, GitHub offline) is named as unknown, never shown as empty.

Change nothing.

## Gotchas

- Grilling, decisions and gated steps happen here; implementation never does.
- After the merge, `scripts/clean_merged.py` removes the item's worktree, and with it the brief
  and the report.
- Coordination across repositories is outside this skill.
