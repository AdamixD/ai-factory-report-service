# Kinds of work and their paths

Classify the request by what it asks for, then check it against the state. The
path is a chain of skills; the router names the first link that is not done.

| Kind | Recognised by | Path (skills) | Branch |
|---|---|---|---|
| new material | an attachment, "I have a document", a file in `incoming/` | `af-intake`, then a requirements change if it changes what is wanted | `docs/` (lean) |
| new product repository | in core: "set up a new product", "create a product repository" | `af-setup` (new product: interview, `factory init`, the GitHub repository on a yes, bootstrap; then, in the new repository, `af-setup` resumes the setup list and the product-level path follows; core FR-61, core ADR-0101) | – |
| product idea, epic | no accepted FR, stage P0a/P0b, "new product" (in a product repository) | `af-intake` → `af-grilling` (product) → `af-requirements` → `af-roadmap` | `docs/` (lean) |
| requirements change | "we change / drop / add …" to agreed behaviour | `af-grilling` (product) → `af-requirements` (change request) → `af-roadmap` | `docs/` (lean) |
| feature | a `ready` roadmap item (product and core); new behaviour that no roadmap item names goes to `af-roadmap` first, and to the requirements path when no FR covers it | `af-grilling` (feature) → `speckit-specify` … `speckit-implement` (`af-prototype` at P1, `af-ui` for screens) → `af-code-review` → `af-pr` → `af-merge` | `feat/` (full) |
| bug | "does not work", "broken", a failing test, wrong output | `af-triage`: a violated FR or NFR → defect (full path with a defect spec, issue type Bug); none → requirements change | `fix/` (full) |
| hotfix | a defect on `main` the maintainer wants fixed in production | `af-triage` → full path on `hotfix/<N>-<slug>` → `af-code-review` → `fix/<N>-<slug>` (the hotfix plus a merge of `develop`; the hotfix branch never takes `develop`) → `af-pr` → `af-merge` into `develop` first; then `af-pr` from the hotfix branch into `main` → `af-merge --hotfix` (core ADR-0006, core ADR-0065) | `hotfix/` from `main`, then `fix/` |
| spike | "let's check whether …", an experiment | the experiment; the outcome through `af-adr` or `af-requirements`; never merged | `spike/` |
| chore, refactor | a change without new behaviour outside `docs/` | full path (core NFR-10) | `chore/`, `refactor/` |
| documentation | only `docs/` changes: wording, links, catching up | lean path: `af-pr`; the changed paths decide, not the branch type (core ADR-0019) | `docs/` |
| decision | "decide", "record", choosing between options | `af-grilling` → `af-adr` | `docs/` (lean) |
| acceptance | stage P2: the prototype is shown to the product owner; the roadmap task `T-<nn>` of the P2 epic | `af-prototype` (acceptance) | `docs/` (lean) |
| derivation | stage P3: data model and contract; the roadmap task `T-<nn>` of the P3 epic | `af-derive-model` | `feat/` (full) |
| model change | after P3: a column, type, precision, length, enumeration, key or relationship changes, or a new source version changes a type (core ADR-0039); before P3 it is a prototype change (`af-prototype`) | `af-grilling` (kind of change, compatibility, data in production) → `af-requirements` only when an FR or NFR changes its wording → `af-derive-model` (change) → `speckit-specify` … `speckit-implement` → `af-code-review` → `af-pr` → `af-merge` | `feat/` (full) |
| withdrawal | "withdraw", "cancel" or "drop" a Jira ticket, an issue or a roadmap row | [withdrawal.md](withdrawal.md): reason, `scripts/withdraw.py` preview, confirmation, `--yes`; the rows through `af-roadmap` → `af-pr` → `af-merge` (core FR-51, core ADR-0082) | `docs/` (lean) for the rows |
| not this product | an intake issue from Jira that belongs to another product | `af-intake` ("Not this product": write access, refused after the hand-over, reason, confirmation, the label `wrong-product`, the issue closed as not planned); `tracker-sync` releases the ticket (core FR-53, core ADR-0079) | – |
| check Jira | "check Jira", "sync Jira now", the bot's alarms | `python3 scripts/tracker_read.py check` (write access; dispatches `tracker-sync` in mode `full` on `develop`, waits, prints the report); `report` reads the latest run of the bot without dispatching (core FR-57, core ADR-0078) | – |
| Jira key | a key such as `AF-12` in the request | `python3 scripts/tracker_read.py ref AF-12` gives its Ref (issue or row), then the request goes on with that subject; without the token, the `intake` issue holding the key (core FR-57, core ADR-0079) | – |
| release | "release", `develop → main` (maintainer only) | `af-merge --release`; sync to products comes from the tag (core ADR-0021) | – |

Core has no product stages P0a–P5 and no source materials: its roadmap has
core's stages KM2–KM5 (core ADR-0044), so in core the first four rows reduce to
`af-grilling`, `af-requirements` and `af-roadmap`, and a feature starts from a
roadmap item as in a product.

Rules every kind follows:
- Every issue has a type (core ADR-0040, core ADR-0043): a feature's issue is a
  User Story (the roadmap item's issue, a sub-issue of its epic's), a bug's or
  hotfix's a Bug (no roadmap row, no parent), any other work's
  a Task. `af-roadmap`, `af-triage` and `af-requirements` create them; an epic is
  never worked on directly, only through its items.
- A work branch comes from the `speckit-specify` hook for the full path, or from
  `.specify/extensions/ai-factory/scripts/bash/create-feature-branch.sh` for a
  lean or spike branch, always for an existing issue (core NFR-06).
- Every change reaches `develop` through `af-pr` and `af-merge`; nothing is
  pushed or merged without the maintainer's yes.
