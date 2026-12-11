# Withdrawing work

Work is withdrawn in the chat, at any stage (core FR-51, core ADR-0082): a Jira ticket, an issue or a
roadmap row turns out unnecessary. The person asking needs write access to the repository; the agent
keeps the order of steps, and merged code wins over a withdrawal. It works with or without Jira; with
Jira the bot projects the result as Done (Won't Do) (core ADR-0081).

## Recognise the subject

| The person names | Subject |
|---|---|
| an issue, `#12` | that issue; an `intake` issue is an intake (below) |
| a row, `E8`, `US-40`, `T-52` | the row and its issue; an epic with its unfinished rows |
| a Jira key, `ABC-12` | its Ref: `python3 scripts/tracker_read.py ref ABC-12` prints the issue or row (another repository's Ref: withdraw it there); exit 3, not registered: a draft (below); exit 2, not read (no `JIRA_READ_TOKEN`, Jira down): the `intake` issue whose body holds `<!-- jira:start ABC-12 -->`, else ask for the issue number or the row ID (core FR-57) |
| a Jira draft the bot has not registered | outside the platform: its author moves it back to New or leaves it |

## Steps

1. **Ask** for the reason and on whose behalf (a product owner, a customer), when the request does
   not say. Done when you have a reason in one sentence.
2. **Preview**: `python3 scripts/withdraw.py <subject> --reason "<reason>" [--on-behalf-of "<name>"]`.
   It changes nothing and prints the consequences: the open pull requests it closes first, the
   issues it then closes as not planned (or only records), the rows `af-roadmap` will set `dropped`,
   the rows it keeps (`done`) and what it refuses. Exit 1 is a refusal (no write access, an unknown
   subject, nothing to withdraw): say why and stop; exit 2 means GitHub or git could not be read.
3. **Show and confirm**: show the preview in the person's language and ask once. Continue only on an
   explicit yes given in this session for this preview; a yes to anything else does not count.
4. **Carry out**: the same command with `--yes`. It closes every open pull request of the work first,
   each with the record, then the issues, then removes the assignees of the issues it closed (the claim
   ends, core ADR-0109); it stops at the first failure and names what was done.
   A merge train already running for a closed pull request refuses it. When rows drop, it then
   opens the Task `Record the withdrawal of <subject>` (parent: the current epic, unless it is the one
   withdrawn): the roadmap pull request needs an issue that is not withdrawn, since the gate and
   the train stop every branch of a withdrawn one.
5. **Rows**: for a story, a task or an epic, hand the rows the script printed to `af-roadmap`: on the
   branch the script names, `docs/<task>-record-withdrawal-<subject>` (made with the core extension's
   `create-feature-branch.sh --type docs`), it sets them `dropped` with the record line in Notes; the
   pull request says `Closes #<task>` and merges through `af-merge` (`af-pr`, then `af-merge`). A Bug
   and an intake issue have no row and no Task.
6. **Report**: what was closed, the record line, and the roadmap pull request when there is one.

## Precedence

1. Code merged into `develop` wins: a pull request of the work merged into `develop` (from
   `<type>/N-…`, or with `Closes`, `Fixes`, `Resolves` or `Refs #N`) makes the script refuse that
   issue. Offer to close the work on what exists (the issue completed, the row `done`) or a revert as
   new work. An epic's `done` items stay `done`.
2. Pull requests close first, then the issue or the row.
3. `af-pr` and `af-merge` refuse withdrawn work: the router's gates `withdrawn` and `withdrawn-merge`
   and the merge train read the same rule (`scripts/ci/withdrawal_rules.py`), which stops a parallel
   session finishing a pull request.
4. `dropped` wins over a claim: a live branch does not bring the work back.
5. Done is monotonic: a reopened withdrawn issue stays withdrawn and the router shows an alarm
   (`github.reopened`); a change of mind is a new intake.

## The record

A comment on each closed issue and pull request, first line
`Withdrawn by @<login> (on behalf of <name>): <reason>`, then the marker `<!-- af-withdrawn -->`,
which the rule reads (a quoted or hand-written line without it does not withdraw anything). A row's
Notes carry the same line without the marker. Never write the marker by hand: run the script.
