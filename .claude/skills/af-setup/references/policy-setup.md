# Setup (generated from policies/setup/POLICY.md – do not edit)

- GR-SET-001 SHOULD: An interview for parameters offers every value the agent can read, asks only for the rest, takes list options from core, validates each answer, and shows the full set as a table with the question "save?" before writing anything.

  ```text
  # Incorrect
  What is the product name? (next message) Which owner? (next message) Which stacks? (next message) …
  then init runs without showing what it will write.
  # Correct
  Round 1 – please confirm or change:
    owner example (core's owner) · stacks: none (react, fastapi available) · agent tools: claude, copilot ·
    directory ~/Projects/ai-factory-<name> · Jira: no
  and answer: product name? visibility (private, or public for a pilot with fictitious data only)?
  (after the answers) | product | invoices | … – Save and run factory init? [Yes / Change a value]
  ```

- GR-SET-002 SHOULD: A setup step only the human can do is one link and one action, then a check the agent runs itself; the agent offers "skip for now", which leaves the step open and its gate closed.

  ```text
  # Incorrect
  Install the sync App: see docs/runbooks/sync-app.md, sections 1–4, then tell me if it worked.
  # Correct
  Step sync-app (you): open https://github.com/settings/installations → Configure ai-factory-sync →
  Repository access → add example/ai-factory-invoices → Save.
  Tell me when it is done – then, on your yes, I dispatch a dry run and read the setup list again.
  [Done / Skip for now]
  ```
