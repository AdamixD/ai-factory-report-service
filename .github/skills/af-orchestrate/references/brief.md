# The brief and the lead's records

## Files

The lead keeps its records in git's own directories: never committed, never in `git status`,
readable by any later lead session.

| File | Path | Written | Removed |
|---|---|---|---|
| brief | `$(git -C <worktree> rev-parse --git-dir)/af-brief.md` | when the item starts | with its worktree |
| last report | `$(git -C <worktree> rev-parse --git-dir)/af-report.md` | when a report arrives (replaces the previous one) | with its worktree |
| queue | `$(git rev-parse --git-common-dir)/af-queue.md` | when an item waits or starts | – (entries move out) |

## Template

The worker receives the same text as its start message.

```markdown
# Brief: <roadmap ID> #<issue> <title>

## Item
- Roadmap: <ID> (<epic>); issue #<n>, type <User Story | Bug | Task>
- Branch: <type>/<issue>-<slug> from develop (the first step creates it)
- Worktree: .worktrees/<issue>-<slug>

## Grounded input
- Cited: FR-…, ADR-…
- Q: … → A: …

## Owns
- <path or glob>        # exclusive: no other item in flight may own it

## Shares
- docs/roadmap.md: own rows: <ID>
- docs/GLOSSARY.md: append
- docs/requirements/requirements.md: own rows: <IDs allocated>

## IDs allocated
- <ADR-NNNN, FR-NN, CR-NNN, T-NN, US-NN> or none

## Stop points
<the stop points of references/report.md; narrowed here if needed>

## Report
<the report format of references/report.md>

## Lead
Return the report as your final message to the lead; never ask the human.
```

Rules:

- `Owns` is not empty. Paths are from the repository root; a directory ends with `/`; globs
  use `*` and `**`.
- `Shares` lists only files that items change without conflict: append-only files and rows the
  item owns by ID or key. A row of a register gets an ID the lead allocated.
- `IDs allocated`: the lead allocates every new ID before the start with
  `python3 scripts/next_id.py` (core ADR-0069); a worker never allocates one.

## The overlap check

Run it before the slot check, so an overlapping brief is refused even when every slot is full.
Compare each `Owns` entry of the new brief with each `Owns` entry of every item that still has a
brief – in flight, waiting for an answer, `pr-ready` or parked: an item owns its files until its
worktree is removed.

Two entries overlap when:

1. they are equal;
2. one is a directory that contains the other (`docs/` and `docs/a.md`), or
3. a file matches both: list `git ls-files` plus the two entries themselves (a file not created
   yet is compared by its literal path) and test each against both patterns.

`Shares` entries never conflict. On an overlap, refuse the brief and name the entry, the file
and the other item, for example: "Not started: `docs/tech.md` is owned by US-47 (#512). Narrow
the brief or wait until US-47's worktree is removed."
