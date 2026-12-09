# Preset `ai-factory-fastapi`

Spec Kit preset of the stack `fastapi` (ADR-0024, ADR-0027), installed by
`factory init` in products with `--stack fastapi`, after `ai-factory-base`.

| Template | Strategy | What it adds |
|---|---|---|
| `plan-template` | append | section "Stack fastapi (`api/`)": contract, domain slice, data, upstreams, tests, checks |
| `tasks-template` | append | per-story tasks of the stack: canon, models and migration, repository, service, schemas and router, upstream client, checks |

Install (at the Spec Kit pin in `.factory/speckit.lock.json`):

```bash
uvx --from git+https://github.com/github/spec-kit.git@<commit> specify preset add --dev speckit/presets/ai-factory-fastapi --priority 5
```

A stack `<name>` links to `speckit/presets/ai-factory-<name>/` and
`speckit/bundles/ai-factory-<name>/` by name. A change here bumps `version` in
`preset.yml` and in `speckit/bundles/ai-factory-fastapi/bundle.yml`.
