---
name: speckit-ai-factory-feature
description: Create the work branch <type>/<issue>-<slug>, claim the GitHub issue and name the spec directory after it
compatibility: Requires spec-kit project structure with .specify/ directory
metadata:
  author: ai-factory-core
  source: ai-factory:commands/speckit.ai-factory.feature.md
  version: 0.2.0
user-invocable: true
disable-model-invocation: false
---

# Create the AI Factory work branch

Create the work branch `<type>/<issue>-<slug>`, claim the issue, and determine the
spec directory `specs/<issue, 3 digits>-<slug>` for the feature (constitution,
"Branching and Delivery"; ADR-0004). This command creates the **branch only**; the
spec directory and its files are created by the core specify command.

## User Input

```text
$ARGUMENTS
```

You **MUST** consider the user input before proceeding (if not empty).

## Inputs

1. **Issue number** – the GitHub issue the work belongs to (`#12`, `issue 12`,
   or a GitHub issue URL). If the input has none, **stop and ask** the user for it.
   Never invent a number, never use the next free number, and never create an issue
   unless the user asks you to.
2. **Type** – one of `feat`, `fix`, `chore`, `docs`, `refactor`, `spike`, `hotfix`. Use the type the user gives. Otherwise infer it from the description
   (`feat` for new behaviour, `fix` for a bug, `chore` for tooling or process) and
   say which type you chose.
3. **Short name** – 2-4 words in action-noun form (for example `merge-train`,
   `fix-payment-timeout`); reuse the issue's wording where it fits.

## Execution

Run once, from the repository root:

```bash
.specify/extensions/ai-factory/scripts/bash/create-feature-branch.sh --json \
  --type <type> --issue <number> --short-name "<short-name>"
```

- The script branches from `develop` (`hotfix` from `main`); pass `--base <branch>`
  only if the user names another base.
- It refuses an invalid type or issue, an existing branch, or an existing spec
  directory for the same issue. Report the error and stop; do not retry with
  another number or name.
- After creating the branch it claims the issue for the person running it
  (`gh issue edit <number> --add-assignee @me`): the claim shows the work as In
  Progress in Jira (core ADR-0109). Choosing the item is the approval for the
  claim, in the lead's session and in a worker alike. When the claim cannot be
  made (no `gh`, not signed in, refused) the script warns, keeps the branch and
  exits 0: report the warning and the command it names, and go on.

## Output

The script prints JSON with `BRANCH_NAME`, `FEATURE_NUM`, `SPECIFY_FEATURE_DIRECTORY`,
`BASE` and `CLAIMED`. Report the branch name and whether the issue is claimed, then continue the specify command with
`SPECIFY_FEATURE_DIRECTORY` set to the printed value: it counts as **explicitly
provided**, so the specify command uses it as-is instead of generating a
sequential number.