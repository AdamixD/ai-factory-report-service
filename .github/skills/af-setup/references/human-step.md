# A step only the human can do

Read before any setup step whose `actor` is `human`, and before any step that needs a secret
(core ADR-0101, core FR-61). The rule is GR-SET-002 in [policy-setup.md](policy-setup.md) (generated from
core's `policies/setup`).

## The shape

1. **Name the step** by its `id` and say why it is open (the setup list's `reason`, in plain words).
2. **One link**: the page where the action happens (a GitHub settings page, the App's installations); the
   runbook section from the step's `runbook` field only as "background", never as the instruction.
   A step whose action is a command (the bootstrap's first push) has no page: the command is the action, typed by
   the human with a leading `!` in the Claude Code prompt or in their own terminal; you never run it yourself.
3. **One action**: what to click or type, in one sentence. A step that needs more than one action (the
   Actions events policy: a name, a rule and its events) still gets one sentence with the values to enter.
4. **Ask** whether it is done, with "skip for now" as the other answer (the tool's question interface where
   it has one).
5. **Check it yourself**: run `python3 scripts/factory_status.py --json` again and read the step's `state`
   and `reason`. `done` → say so and go on. Still `todo` → give the new reason and offer to retry or skip.
   `null` (unknown) → give the reason (GitHub not read); never call it done. A bootstrap step (before the setup
   list) uses its own check from [steps.md](steps.md) instead: the policy read, or step 5's `ls-remote`.

## Skip for now

The step stays `todo` and the gate `setup-incomplete` stays closed, so new work stays blocked; say this in
one line. Go on to the next `todo` step. At the end of the run list every skipped step with its one action,
so the human can come back to it ("continue the setup" resumes at the first `todo`).

## Not applicable

A step the human says does not apply (a product that will never be synced) becomes `n/a` only through the
profile key in `.factory/factory.yaml`, with a reason (core ADR-0101):

```yaml
setup-not-applicable:   # setup steps the maintainer marked n/a (core ADR-0101)
  sync-app: <reason in the human's words>
```

- Before the product's first commit (the new-product entry): write the key directly, then it is part of the
  first commit.
- Later: a change of `.factory/factory.yaml` lands through a pull request. Name the key and the reason, and
  propose a Task for it (its issue after the human's yes); never commit it to `develop`.

## Secrets

A secret never passes through the chat (GR-CHAT-006, always on):

- Name the command the human runs in **their own terminal**, with the secret's name and destination, for
  example `gh secret set JIRA_TOKEN --env jira --repo <owner>/<repo>` (in Claude Code the human can type it in
  the prompt with a leading `!`; it then asks for the value, which never reaches the chat).
- Never ask for the value, never put it in a command you run, never echo it.
- Check only that it exists: the setup list (it reads secret names, never values), or
  `gh secret list --env <env> --repo <repo> --json name`.
- A value pasted into the chat anyway: never repeat it, tell the human it is now in the chat log and must be
  revoked and replaced the same way (GR-SEC-003).

A value that is not a secret (the Jira service account's e-mail for `JIRA_USER`, a site URL) may be given in
the chat; the agent sets it after the human's yes.
