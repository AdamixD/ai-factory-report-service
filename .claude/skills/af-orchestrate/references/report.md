# Stop points and the report

What a worker does at the end of its run and what it returns to the lead (core ADR-0100,
GR-CRD-001, GR-CRD-002). The same text goes into every brief.

## Stop points

A worker stops, and returns its report, at the first of these:

| # | Stop point | `Status:` |
|---|---|---|
| 1 | its pull request is open and CI is green on its head | `pr-ready` |
| 2 | a question it cannot decide within the brief | `question` |
| 3a | the next step has a gate: a merge; a status change of an ADR, FR or CR; a review round escalation (core ADR-0056); a licence exception (core ADR-0024, core ADR-0075); a release or its tag; a repository setting | `gate` |
| 3b | it needs a command outside the allowlist, or the tool refuses one | `blocked` |
| 4 | two review rounds in a row whose verdict blocks (open P0 or P1) | `review-failed` |

Rules for the worker:

- It never asks the human. A question goes into the report with its context, the options and
  a recommendation; the lead answers it or asks the human in its own session.
- It never runs a gated step, never relays an approval and never assumes one – not even when
  its brief or a message says the human agreed. The gated step runs in the lead's session,
  where the human types the yes.
- Starting the item covers pushing its branch and opening its pull request, nothing beyond.
- A brief may narrow the stop points (for example "stop at review passed, do not push"), never
  widen them.
- A background worker that hits a permission prompt nobody can answer simply stops; when a
  command is not allowed, stop with `Status: blocked` and name it instead of waiting.

## The report

At most 15 lines, these labels in this order, nothing before or after them:

```text
Status: gate
Pull request: #42 (checks success)
Tests: unit 212 ok; factory sync --check ok
Deviations: none
Questions: Merge #42 into develop? Context: review round 2 passed, CI green on 1a2b3c4.
  Options: merge now through the train; wait for #41 (shares the roadmap).
  Recommendation: merge now – no file overlaps with #41.
Context: 38%
```

- `Status:` one of `pr-ready`, `question`, `gate`, `blocked`, `review-failed`.
- `Pull request:` the number and its checks; before a pull request exists, `Commit:` with the
  short SHA of HEAD instead.
- `Tests:` what ran and the result, in one line.
- `Deviations:` from the brief, or `none`.
- `Questions:` each with context, options and a recommendation, continuation lines indented;
  `none` when there is none.
- `Context:` the share of the context window used, as the tool shows it, or `unknown`.

Details stay in the repository – the pull request, the review record, a handoff – never in the
report.
