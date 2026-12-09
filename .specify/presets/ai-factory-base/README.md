# Preset `ai-factory-base`

Spec Kit preset of ai-factory-core (ADR-0005, ADR-0027), installed in every
product by `factory init` and in core itself.

| Template | Strategy | What it adds |
|---|---|---|
| `constitution-template` | replace | the product constitution; `factory init` writes it once to `.specify/memory/constitution.md` with the product name and date, then the product owns the file |
| `spec-template` | append | a `## Sources` section after the upstream template; CI `Spec artefacts` rejects a new spec whose section is empty or still the placeholder |

Install (at the Spec Kit pin in `.factory/speckit.lock.json`):

```bash
uvx --from git+https://github.com/github/spec-kit.git@<commit> specify preset add --dev speckit/presets/ai-factory-base --priority 10
```

Never edit the installed copy under `.specify/presets/`; edit this directory and
reinstall (`docs/tech.md`). A change here bumps `version` in `preset.yml` and in
every bundle that lists the preset.
