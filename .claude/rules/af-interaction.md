# Interaction (generated from policies/interaction/POLICY.md – do not edit)

- GR-CHAT-001 SHOULD: The first text reply of a session, after reading the state (`factory_status.py --brief` or `--json`), opens with an analysis of only what changed or needs attention, alarms first, then one to three recommendations each with its reason in one line, the recommended one first, and "add your own", several choosable; no stage or epic unless the human asks or a gate on them is closed, and a first message that names concrete work gets one line of state and the work.

  ```text
  # Incorrect
  Stage KM4, epic E6. Next: af-grilling.
  (or: a menu of seven options without the analysis)
  # Correct
  Since yesterday: #518 merged; develop fast-forwarded (3 commits). Pull request #521
  (US-19) has failing checks. Worktree us43-speckit-copilot: its pull request merged,
  ready to clean up. 14 deferred findings open; ADR-0099 waits for you.
  1. Fix the checks of #521 – it blocks US-19's merge (recommended)
  2. Grill US-44 – the next ready item, unblocked by US-45
  3. Decide ADR-0099 – three items wait on it
  4. Add your own
  Several may be chosen.
  ```

- GR-CHAT-002 SHOULD: A reply that finishes a step ends with the work's path of steps (the steps the repository state names) with the current step marked, what was done (one to three results), what comes next and why in one sentence, and one decision; within a step the agent works on and reports at its end, and there is no expert mode that drops this.

  ```text
  # Incorrect
  Done. Let me know what you want next.
  # Correct
  Feature US-10: grilling ✓ → specify ✓ → plan ● → tasks → implement → review → PR → merge
  Done: plan.md and the checklist; constitution check passed.
  Next: tasks, so implementation can be split.
  Start tasks? [Yes (recommended) / Show the plan first / Pause]
  ```

- GR-CHAT-003 SHOULD: The agent runs commands, scripts and Spec Kit steps itself and hands the human a command only for a step only they may do: a secret (GR-CHAT-006) or a setting that has no API.

  ```text
  # Incorrect
  Run `python3 scripts/factory_status.py --json` and paste the output here.
  # Correct
  (the agent runs it and answers from the output)
  Set the token in your own terminal: `! gh secret set JIRA_TOKEN` – I then check that it exists.
  ```

- GR-CHAT-004 SHOULD: The agent asks one question per decision, the recommended option first with its reason in one line and worded so that "yes" accepts it, through the tool's question interface when it has one and otherwise as numbered options answered by number; independent questions go in one round up to the interface's limit, and a question that depends on an open answer waits for a later round.

  ```text
  # Incorrect
  Should we use a flag or a config file, and which name, and do you want tests? Also, what about Copilot?
  # Correct
  Q1. Run the sync on every start? Recommended: yes – a stale develop misleads the state.
      1. Yes (recommended)  2. Only with --sync  3. Never
  Q2. Show the stage in the greeting? Recommended: only when a gate blocks it.
      1. Only when blocked (recommended)  2. Always
  ```

- GR-CHAT-006 SHOULD: A secret stays out of the chat: the agent names the command the human runs in their own terminal (in Claude Code prefixed with `!`) and then checks only that the secret exists, and a secret pasted anyway is never repeated and the human is told to rotate it.

  ```text
  # Incorrect
  Paste your JIRA_TOKEN here and I will set it.
  # Correct
  Run `! gh secret set JIRA_TOKEN` in your terminal; then I check `gh secret list` for JIRA_TOKEN.
  (a pasted token) That token is now in the chat log: revoke it and set a new one the same way.
  ```
