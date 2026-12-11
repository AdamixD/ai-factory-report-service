# The interview

Read before the new-product entry asks anything (core ADR-0101, core FR-61). The rule is GR-SET-001 in
[policy-setup.md](policy-setup.md) (generated from core's `policies/setup`).

## Read first (from the core checkout)

- core clean: `git status --porcelain` prints nothing; otherwise stop and say which files block it.
- owner: `owner.login` of `gh repo view --json owner`.
- stacks: the directories of `stacks/*/stack.yaml`, without `common`.
- agent tools: `claude` and `copilot` (the profile's `agents:`).
- target: the parent of the directory that holds `git rev-parse --path-format=absolute --git-common-dir` (core's
  main clone, also from a core worktree), plus `ai-factory-<name>`.
- Jira site: `jira.site` of core's `.factory/factory.yaml`, when present.

## The rounds

One question per decision, the recommended answer first (GR-CHAT-004), through the tool's question
interface where it has one, otherwise numbered options.

1. **Round 1**: the offered values for confirmation (owner, stacks, agent tools, target, Jira "no") together
   with the open ones: the product name and the visibility. The visibility has no default: public only for a
   pilot whose sources, fixtures and issues hold fictitious data only (core ADR-0046), private otherwise.
2. **Round 2**, only when the human wants Jira: the site (offered from core), the project key and the label
   (offered `af-<name>`). The token is never part of the interview (`references/human-step.md`).
3. **The table** of every value, then "Save and run factory init?" with "change a value" as the other answer.

## Validation

Check each answer when it arrives; on a failure say why and ask again for that value only.

| Value | Valid when |
|---|---|
| product name | `^[a-z][a-z0-9-]*$`, and `gh repo view <owner>/ai-factory-<name>` fails with "Could not resolve" (no such repository) |
| owner | `gh api users/<owner>` answers |
| visibility | `private` or `public` (public: the human confirmed fictitious data only) |
| stacks | each is one of the offered stacks; none is allowed |
| agent tools | a non-empty subset of `claude`, `copilot` |
| target | absent, or an empty directory |
| Jira site | `https://<host>` |
| Jira project | `^[A-Z][A-Z0-9]+$` |
| Jira label | non-empty, no spaces |

## After "save"

1. Write the answers file to a new temporary directory outside both repositories (`mktemp -d`), keys as the
   flag names of `factory init` (US-47): `product`, `target` (absolute), `stacks` (list), `agents` (list).
   No `skip-speckit`.
2. From the core checkout: `uv run generator/factory_init.py --answers <file>`. A failure: show its list and
   stop; nothing is created on GitHub. Delete the temporary directory either way.
3. Jira yes: in the new product's `.factory/factory.yaml` replace `external-tracker: none` by
   `external-tracker: jira` and the `jira:` block (`site`, `project`, `label`; `docs/runbooks/jira-overlay.md`
   section 3 shows its form), before the first commit, so the `jira` setup step is open from the start.
4. A step the human already called not applicable: write `setup-not-applicable:` with the reason now
   (`references/human-step.md`).
