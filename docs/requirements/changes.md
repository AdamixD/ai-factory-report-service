# Change requests

Changes to the requirements after the baseline: the product passed stage P0b (`docs/roadmap.md` exists).
The `af-requirements` skill maintains it; the format is in its
`references/change-requests.md`.

Rules:
- IDs `CR-NNN` are never reused; new rows are appended with the next free ID (`python3 scripts/next_id.py --kind CR`: `develop` and every open pull request).
- Type: `add`, `change` or `withdraw`. Status: `proposed → accepted | rejected`.
- The register's Source column, `docs/roadmap.md` and acceptance records cite a change
  request by its ID; CI (`Document IDs`) rejects duplicate and unknown CR IDs.

| ID | Change | Type | Requirements | Origin | Impact | Issue | Status |
|---|---|---|---|---|---|---|---|
| CR-001 | Consumers authenticate with OAuth2 client credentials of the identity provider instead of API keys, and the report types a consumer may create become roles of its token | change | FR-14 → FR-18, FR-11 → FR-19, FR-15 | product owner (coordinator) 2026-12-09, accepted by the maintainer 2026-12-09: core guardrails GR-AUTH-003 (no endpoint accepts an API key) and GR-AUTH-004 (every operation requires a role from the token) take precedence; a deliberate deviation from SRC-02@v1 §3.1–3.2 that keeps its intent (application-to-application authentication, no sign-in of people, one mechanism for every operation including download); secret rotation and the 90-day lifetime move to the identity provider's configuration; request limits stay per client ID | docs/product.md (Scope, Non-goals); GLOSSARY API key, client ID, role; docs/domain-model.md (API key, BR-01, BR-02, lifecycle); roadmap E2; docs/data-model.md and contracts/openapi.yaml (T-01) | #6 | accepted |
| CR-002 | The recipe card input accepts four optional, additive fields – rawMaterialCode per item, approverName, deviations[] and supersededBy – and the card prints them when sent, so that formula-maker can print its full recipe card; an input without them is accepted and rendered as before | change | FR-05 → FR-20 | product owner (coordinator) 2026-12-09, on formula-maker's request from its E4 grilling (P4; its US-14 depends on it); additive and non-breaking for blade-maker and every other consumer; built after US-03 | roadmap US-05 (#29) and E3; docs/product.md Constraints (Data: "Reports carry no approver's name" no longer holds; af-requirements updates it when the maintainer accepts CR-002); GLOSSARY approver, deviation, raw material code, superseding version; contracts/openapi.yaml RecipeCardInput (af-derive-model, a non-breaking minor version); docs/data-model.md report_file.file_bin (its description and classification: the stored card may hold the approver's name, a person's name, for 30 days; af-derive-model in US-05, a description-only model change); a new template version recipe-card v2 (FR-16); docs/generated/schema.sql and docs/domain-model.md unchanged (no column, relationship or rule changes; the input itself is never stored, BR-09); on acceptance the roadmap row of US-02 keeps FR-05 as its trace (af-roadmap) | #28 | proposed |
