# Roadmap – report-service

## Stage
- Current: P5
- Stages: P0a, P0b, P3, P4, P5
- Gate: none after P5, the last stage – the first production release serves formula-maker and blade-maker before the DocGen 1.x cutover on 31.03.2027 (SRC-02@v2 §6.1); P4 → P5 passed on 2026-12-10 (#56): every operation of `contracts/openapi.yaml` 0.5.0 built, no `x-planned` marker, no open deferred review findings
- Done when: every Now item is done

## Now
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|
| E5 | P5 delivery: target platform, availability and operations | – | E7 | in-progress | #57 | product owner's E5 grilling round 1 (#56, 2026-12-10): Azure through core US-31, Entra ID, Azure Blob Storage, request-limit counters in PostgreSQL (ADR-0003), one EU region, staging and production; also NFR-02, NFR-04, NFR-08; nothing creates or deploys cloud resources until the maintainer lifts the no-cloud-deployment constraint (2026-12-08); targets: staging 2027-01-31, production 2027-02-28, both depend on the maintainer lifting that constraint, and the PO escalates by 2027-01-15 if core US-31 or that decision is missing |
| T-02 | Share the request limit's counters between API replicas in PostgreSQL | – | – | done | #58 | NFR-02; ADR-0003 (accepted 2026-12-10); table request_cnt (unlogged, migration 0005), contract unchanged; folded in R3-1..R3-4 of specs/045-async-report-generation/review.md (recorded in specs/058-shared-request-limit-counters/review.md) |
| T-03 | Keep report files in Azure Blob Storage, streamed through the API | – | – | done | #70 | BR-13 (docs/data-model.md, the GR-DATA-018 deviation ends); a private container, the contract unchanged; report_file.blob_name replaces file_bin (migration 0006 dropped the stored files, PO Q1); core T-74 (ai-factory-core v0.4.1, synced in #69) brought Azurite to api/compose.yaml and CI; the production credential (managed identity) comes with core US-31 and is wired in T-05; specs/070-blob-report-files/ |
| T-04 | Register report-service in Microsoft Entra ID for staging and production | – | – | planned | – | FR-18, FR-19 stay; profile entra; contracts/idp.yaml applied by the identity team, roles assigned to formula-maker and blade-maker, OIDC_MATRIX=1 run (docs/runbooks/idp-compatibility-matrix.md); waits for core US-31 (v0.5.0) and the maintainer lifting the no-cloud-deployment constraint (2026-12-08) |
| T-05 | Deploy staging and production on core's Azure workflow | – | T-02, T-03, T-04 | planned | – | NFR-04, NFR-08, ADR-0002: API and worker each at least 2 replicas, the worker scaled on queued reports, migration one-off job, hourly purge job, the Blob Storage account and private container of T-03 with its lifecycle rule and the managed identity that reaches it (core US-31 decides the credential), PostgreSQL Flexible Server without zone-redundant HA, point-in-time backups 7 days, /ready probe, OpenTelemetry to Azure Monitor and alerts, docs/runbooks/operations.md; the deployment topology is recorded here after core's US-31 ADR, not in an ADR of its own; waits for core US-31 (v0.5.0) and the maintainer lifting the no-cloud-deployment constraint (2026-12-08) |
| T-06 | First production release with contract 1.0.0 and the consumers moved off DocGen 1.x | – | T-05 | planned | – | contract 1.0.0 with the content of 0.5.x (af-derive-model), develop → main, formula-maker and blade-maker informed and migrated before 31.03.2027 (SRC-02@v2 §6.1); waits for core US-31 (v0.5.0) and the maintainer lifting the no-cloud-deployment constraint (2026-12-08) |
| T-07 | Mark T-03 ready after the core v0.4.1 sync | – | – | done | #71 | af-roadmap refresh after #69; T-04, T-05 and T-06 name core US-31 in its v0.5.0 |

## Next
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|

## Later
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|
| E6 | Bill of materials in XLSX | FR-17 | E4 | deferred | – | Could; returns when a consumer asks for it (SRC-02@v1 §7.1) |
| E8 | Completion webhook | FR-26 | E7 | deferred | – | Could (CR-003, SRC-02@v2 §8.1); returns when a consumer commits to using it; its own grilling settles the address, signing, retries and the guard against calls to internal addresses |

## Done
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|
| E7 | Backend: asynchronous generation and 7-day retention (SRC-02@v2) | FR-21, FR-22, FR-23, FR-24, FR-25, FR-27 | E4 | done | #43 | CR-003 accepted (#48); ADR-0002 accepted (#54, #55) |
| US-07 | Keep a report's file for 7 days after it became available (E7) | FR-24 | – | done | #44 | CR-003; merged in #50 (contract 0.4.1, migration 0003) |
| US-06 | Accept reports with 202 and render them asynchronously, with their state, failure and time bound (E7) | FR-21, FR-22, FR-23, FR-25, FR-27 | – | done | #45 | CR-003; also NFR-09, NFR-10, NFR-11, NFR-12, NFR-13; merged in #53 (contract 0.5.0, breaking; ADR-0002; folded in #46) |
| E4 | Backend: bill of materials reports | FR-06, FR-07, FR-08, FR-10, FR-22 | E3 | done | #37 | built FR-02, which FR-22 replaces (CR-003) |
| US-04 | Create a bill of materials in CSV from a bill of materials input (E4) | FR-06, FR-07, FR-08, FR-10, FR-22 | US-03 | done | #38 | contract: POST /v1/bills-of-materials; merged in #41; built FR-02, which FR-22 replaces (CR-003) |
| E3 | Backend: recipe card reports, download, metadata and retention | FR-03, FR-07, FR-08, FR-09, FR-12, FR-16, FR-18, FR-19, FR-20, FR-21, FR-23, FR-24 | E1 | done | #16 | built FR-01, FR-04, FR-13, which FR-21, FR-23, FR-24 replace (CR-003) |
| US-02 | Create a recipe card in PDF, with authentication, roles and the request limit (E3) | FR-07, FR-08, FR-09, FR-16, FR-18, FR-19, FR-20, FR-21 | T-01 | done | #17 | contract: POST /v1/recipe-cards; also NFR-02, the baseline migration and contracts/idp.yaml (formula-maker, blade-maker); built the card layout of FR-05, which FR-20 replaces (CR-002); US-05 adds FR-20's optional details; built FR-01, which FR-21 replaces (CR-003) |
| US-03 | Read a report's metadata and download its file until it expires (E3) | FR-03, FR-12, FR-23, FR-24 | US-02 | done | #27 | contract: GET /v1/reports/{reportId}, GET /v1/reports/{reportId}/file, canon 0.2.0; folded in #26 (deferred findings of #17); merged in #31; built FR-04, FR-13, which FR-23, FR-24 replace (CR-003) |
| US-05 | Accept and print the optional recipe card fields rawMaterialCode, approverName, deviations and supersededBy (E3) | FR-20 | US-03 | done | #29 | CR-002 and FR-20 accepted (#33); formula-maker's US-14 depends on it; contract: RecipeCardInput, canon 0.3.0, a non-breaking change; template recipe-card v2; merged in #36 |
| E1 | P3 data model and contract 0.x | FR-03, FR-06, FR-07, FR-08, FR-09, FR-10, FR-12, FR-16, FR-18, FR-19, FR-20, FR-21, FR-22, FR-23, FR-24 | – | done | #8 | derived for FR-05, which FR-20 replaces (CR-002); derived for FR-01, FR-02, FR-04, FR-13, which FR-21, FR-22, FR-23, FR-24 replace (CR-003) |
| T-01 | Derive the data model and contract 0.x from the domain model, the requirements and the sources | FR-03, FR-06, FR-07, FR-08, FR-09, FR-10, FR-12, FR-16, FR-18, FR-19, FR-20, FR-21, FR-22, FR-23, FR-24 | – | done | #9 | af-derive-model; merged in #15; derived for FR-05, which FR-20 replaces (CR-002); derived for FR-01, FR-02, FR-04, FR-13, which FR-21, FR-22, FR-23, FR-24 replace (CR-003) |
| E2 | Backend: authentication, roles and report access | – | E1 | dropped | – | merged into US-02 of E3: US-01 has no operation of its own (product owner 2026-12-09) |
| US-01 | Authenticate consumers with client credentials and enforce a role per operation (E2) | – | E1 | dropped | – | merged into US-02 (product owner 2026-12-09) |
