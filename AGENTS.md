# AGENTS.md

> Hand-written part, created by `factory init` from ai-factory-core. `CLAUDE.md`,
> `.claude/rules/af-*` and `.claude/skills/af-*` are generated from core; the block
> between the `AI-FACTORY:BEGIN` and `AI-FACTORY:END` markers at the end of this file
> is generated too and replaced by product sync – edit only outside it. The full text
> of the guardrail rules that apply here, with their checks, is `.factory/policies.md`.

## What this repository is
A product built with the AI Factory process (spec-driven development on
github/spec-kit). The process, skills, rules and CI checks come from
ai-factory-core; the product owns its code, `docs/` and `specs/`.

## Start every session
A repository fresh from `factory init` (no commit, or no GitHub remote) is
bootstrapped first by the maintainer: `docs/runbooks/bootstrap.md`.
Then start every session with the `af-factory` skill: it reads the state of the repository
(`python3 scripts/factory_status.py --json`) and names the stage, the next step
and the gates that block it. Do not rely on chat history; the state is in the
repository (`docs/`, `specs/`, issues, pull requests). Report bugs through
`af-triage`: it decides between a defect (a `fix/` branch, regression test
first) and a requirements change.

## Read first
1. `.specify/memory/constitution.md` – principles. The product owns it (written
   once by `factory init` from core's preset `ai-factory-base`); amend it only
   with `/speckit-constitution` in a pull request.
2. `docs/structure.md` and `docs/tech.md` – what lives where, the tools and
   the commands of each stack.
3. Only what the task needs: `docs/sources/README.md` (source materials),
   `docs/requirements/requirements.md` (by ID), `docs/adr/README.md`, and the
   `docs/` files named by the skill you use.

## Rules
- Everything this repository writes is in English. Data in another language keeps
  its language: source materials in `docs/sources/**` (originals and their
  `content.md`) stay in the language they were received in – never translate or
  "fix" them; derived artefacts cite them as `SRC-NN@vN §<section>`. So do UI
  translations (such as the catalogue's Polish dictionary) and the maintainer's
  reasons after `overridden:` in a review record or a pull request description,
  quoted verbatim in the language they were given in (ai-factory-core ADR-0037).
- Add source materials only with the `af-intake` skill; never edit
  `docs/sources/` by hand.
- Never edit generated or installed files: `CLAUDE.md`, `.claude/rules/af-*`,
  `.claude/skills/af-*`, `.claude/agents/af-*`, `.factory/file-classes.json`,
  `.factory/policies.md`, `.factory/policies/`,
  `.claude/skills/speckit-*`, `.specify/` (except
  `memory/constitution.md`). Files copied from core as managed
  (`.github/workflows/ci.yml`, `.github/workflows/review.yml`, `scripts/`,
  `.claude/settings.json`; all listed in `.factory/manifest.json`) change only
  through core and reach this repository by product sync.
- Spec Kit's template resolution needs Python with PyYAML: Claude Code gets it from
  `.claude/settings.json`; other agents and terminals run
  `export SPECKIT_PYTHON_EXECUTABLE=scripts/speckit-python` in the repository root.
- Changes go through Spec Kit, every step: specify → clarify → plan → tasks →
  analyze → implement, on a branch `<type>/<issue>-<slug>` from `develop`. A pull
  request that changes only `docs/` takes the lean path (description from
  `.github/pull_request_template.md`). Start a feature with `af-grilling`.
  Every new spec fills its `## Sources` section: the source materials
  (`SRC-NN@vN §<section>`), issues, requirements, ADRs and roadmap items it relies
  on (CI `Spec artefacts`).
- New requirements through `af-requirements`, decisions through `af-adr` (new
  ADRs are `proposed`; never change an ADR's status yourself). `docs/roadmap.md`
  changes only through `af-roadmap`; a new requirement needs a roadmap item in the
  same pull request (CI `Roadmap`).
- New IDs (ADR, FR, NFR, CR, E, US, T) come from `python3 scripts/next_id.py`: the next
  free one across `develop`, the working tree and every open pull request (core
  ADR-0069). It cannot see branches not pushed yet: with parallel sessions, whoever
  coordinates them allocates those IDs.
- Every issue has a type (core ADR-0040, core ADR-0043): Epic for the current
  epic, User Story for `US-<nn>`, Task for `T-<nn>` and any other work, Bug for a
  defect (`af-triage`; no roadmap row). `af-roadmap` creates the epic's and its
  items' issues as sub-issues; when the owner lacks a type, the issue has none
  and keeps its usual title. The forms in `.github/ISSUE_TEMPLATE/` set the type
  for people in the browser.
- `contracts/openapi.yaml` is the only API canon: a pull request that changes an
  OpenAPI draft under `specs/<feature>/contracts/` updates it too (CI `Contract`).
- Business rules travel to the backend as invariant vectors `tests/vectors/<invariant>.json`
  (core FR-29; format in `tests/vectors/README.md`): `af-prototype` writes one with each
  rule, `af-derive-model` completes them and names them in the contract's `x-invariants`,
  and the backend passes the same files. A rule's cases live only in its vector; assert
  error codes, never messages; decimals are strings (core ADR-0051).
- The data model has three levels (core ADR-0038): the conceptual
  `docs/domain-model.md` (`af-grilling`), the logical `docs/data-model.md` in the data
  model convention and the generated `docs/generated/schema.sql` and package
  `docs/generated/data-model/` (`af-derive-model`; guardrails GR-DATA). Never edit a
  generated file: change the logical model and regenerate them (CI `Data model`). After
  P3 a column, type, key or relationship changes only through `af-derive-model`
  (a "model change", core ADR-0039).
- Commits and pull request titles: `<type>: #<issue> <description>`, with
  `Co-Authored-By` when an agent contributed.
- Before a pull request, review the branch with `af-code-review` (full path: the
  round in `specs/<feature>/review.md`; lean path: the line
  `Review: round <n> at <sha>, verdict <verdict>` in the description; CI `Review
  record` and the `Review summary` comment) and prepare the pull request with
  `af-pr`; it pushes only on the maintainer's yes. Round 1 reviews the whole branch,
  later rounds only the delta; a passing round ends the review, and after round 3
  the maintainer decides.
- Do not push, open pull requests or change repository settings without the
  maintainer's explicit approval. Never push to `main` or `develop`; merge only
  through the merge train (`af-merge`, `scripts/merge-pr.sh`).

## Setup (once per clone)
```bash
git config core.hooksPath scripts/hooks   # pre-push rejects pushes to main and develop (it lets the first push create them)
```

## Checks
```bash
python3 scripts/ci/check_doc_ids.py
python3 scripts/ci/check_sources.py
python3 scripts/ci/check_env_files.py   # CI Secrets also scans the commits with gitleaks (GR-SEC-001)
python3 scripts/ci/check_roadmap.py
python3 scripts/ci/check_contract.py --base origin/develop   # needs uv (uvx) when contracts/openapi.yaml exists
python3 scripts/ci/check_vectors.py   # needs uv (uvx) when tests/vectors/ has files
python3 scripts/data_model_ddl.py --check   # without --check it regenerates docs/generated/schema.sql
python3 scripts/data_model_package.py --check   # without --check it regenerates docs/generated/data-model/
python3 scripts/ci/check_commits.py --title "<pull request title>" --range origin/develop..HEAD --head-branch "$(git branch --show-current)"
python3 scripts/ci/check_breaking.py --title "<pull request title>" --base origin/develop --body-file <description file>   # a breaking change carries ! (core ADR-0074)
python3 scripts/ci/check_spec_artifacts.py --base origin/develop --head-branch "$(git branch --show-current)"
python3 scripts/ci/check_review_record.py --base origin/develop --head-branch "$(git branch --show-current)"
```

<!-- AI-FACTORY:BEGIN -->
## From ai-factory-core (generated by product sync – edit only outside this block)
- Core owns what `.factory/manifest.json` lists (the managed workflows and scripts, the UI
  catalogue, the generated agent files, this block and the block of `.gitattributes`) and the
  Spec Kit install; the core
  repository, tag and commit are in `.factory/factory.lock`. Never edit these files here:
  request the change in core.
- Product sync from a core release opens a pull request from `sync/<issue>-core-vX.Y.Z`
  into `develop`. A file changed here is never overwritten: sync lists it as a conflict and
  CI `Core sync` stays red until it is resolved – take core's version, or request the change
  in core. `.factory/local/` belongs to the product and sync never touches it.
- Local Spec Kit template changes go into `.specify/templates/overrides/`; sync reinstalls
  the rest of `.specify/`, `.claude/skills/speckit-*` and `.github/skills/speckit-*` and keeps
  `.specify/memory/constitution.md`.
- The registers (`docs/requirements/requirements.md`, `docs/requirements/changes.md`,
  `docs/adr/README.md`) and `docs/roadmap.md` merge row by row by ID (`merge=register`, core
  ADR-0073). Enable the driver once per clone before merging `develop` by hand:
  `git config merge.register.driver 'python3 scripts/merge_registers.py %O %A %B %P'`.
- Session start: the first answer of every session runs the `af-factory` skill: it reads
  `python3 scripts/factory_status.py --json` (which first brings a clean `develop` up to date) and
  opens with what changed or needs attention and one to three recommendations, each with its
  reason, naming the gates that block them; a first message that names concrete work gets one
  line of state and the work starts. A start hook's brief state, where one ran, is context, not a
  substitute for that run. `/af-factory`, or the word "menu", brings the guided path back at any
  time – say so when the human seems lost (core ADR-0090, core ADR-0099).
- Spec Kit's template resolution needs Python with PyYAML (`SPECKIT_PYTHON_EXECUTABLE=scripts/speckit-python`):
  Claude Code gets it from `env` in `.claude/settings.json`. An agent whose tool has no repository `env` (the
  Copilot harness) sets it in the same command that runs a Spec Kit script, because no variable carries over to
  its next command (core ADR-0104): `SPECKIT_PYTHON_EXECUTABLE=scripts/speckit-python <script>` in a POSIX shell,
  `$env:SPECKIT_PYTHON_EXECUTABLE='scripts/speckit-python'; <script>` in PowerShell. A human's VS Code terminal
  gets it from `.vscode/settings.json`; another terminal runs
  `export SPECKIT_PYTHON_EXECUTABLE=scripts/speckit-python` once in the repository root.
<!-- AI-FACTORY:END -->
