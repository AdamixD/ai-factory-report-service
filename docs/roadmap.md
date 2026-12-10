# Roadmap – report-service

## Stage
- Current: P4
- Stages: P0a, P0b, P3, P4, P5
- Gate: P5 – every operation of `contracts/openapi.yaml` is built and no `x-planned` marker is left (fastapi stack, core T-29)
- Done when: every Now item is done

## Now
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|
| E7 | Backend: asynchronous generation and 7-day retention (SRC-02@v2) | FR-21, FR-22, FR-23, FR-24, FR-25, FR-27 | E4 | planned | #43 | CR-003; ready once the maintainer accepts CR-003 and its rows |
| US-07 | Keep a report's file for 7 days after it became available (E7) | FR-24 | – | planned | #44 | CR-003; may go before US-06 (product owner 2026-12-10); af-derive-model for the expiry_ts rule, docs/tech.md Report retention; ready once the maintainer accepts CR-003 and its rows |
| US-06 | Accept reports with 202 and render them asynchronously, with their state, failure and time bound (E7) | FR-21, FR-22, FR-23, FR-25, FR-27 | – | planned | #45 | CR-003; not in parallel with US-07 (both change report expiry); also NFR-09, NFR-10, NFR-11, NFR-12, NFR-13; contract 0.5.0, a breaking change of createRecipeCard and createBillOfMaterials (af-derive-model), formula-maker and blade-maker informed before it merges; the ADR of the asynchronous mechanism (af-adr) in its plan; ready once the maintainer accepts CR-003 and its rows |

## Next
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|

## Later
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|
| E5 | P5 delivery: target platform, availability and operations | – | E7 | needs-clarification | – | target platform not chosen yet (docs/product.md, Constraints), nor the production identity provider (US-02 builds on a local one); with them report files move from PostgreSQL to object storage (BR-13, docs/data-model.md), the request limit's counters to a shared store (NFR-02) and the rendering worker of E7 to its own process; decide-at: P5 |
| E6 | Bill of materials in XLSX | FR-17 | E4 | deferred | – | Could; returns when a consumer asks for it (SRC-02@v1 §7.1) |
| E8 | Completion webhook | FR-26 | E7 | deferred | – | Could (CR-003, SRC-02@v2 §8.1); returns when a consumer commits to using it; its own grilling settles the address, signing, retries and the guard against calls to internal addresses |

## Done
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|
| E4 | Backend: bill of materials reports | FR-02, FR-06, FR-07, FR-08, FR-10 | E3 | done | #37 | – |
| US-04 | Create a bill of materials in CSV from a bill of materials input (E4) | FR-02, FR-06, FR-07, FR-08, FR-10 | US-03 | done | #38 | contract: POST /v1/bills-of-materials; merged in #41 |
| E3 | Backend: recipe card reports, download, metadata and retention | FR-01, FR-03, FR-04, FR-07, FR-08, FR-09, FR-12, FR-13, FR-16, FR-18, FR-19, FR-20 | E1 | done | #16 | – |
| US-02 | Create a recipe card in PDF, with authentication, roles and the request limit (E3) | FR-01, FR-07, FR-08, FR-09, FR-16, FR-18, FR-19, FR-20 | T-01 | done | #17 | contract: POST /v1/recipe-cards; also NFR-02, the baseline migration and contracts/idp.yaml (formula-maker, blade-maker); built the card layout of FR-05, which FR-20 replaces (CR-002); US-05 adds FR-20's optional details |
| US-03 | Read a report's metadata and download its file until it expires (E3) | FR-03, FR-04, FR-12, FR-13 | US-02 | done | #27 | contract: GET /v1/reports/{reportId}, GET /v1/reports/{reportId}/file, canon 0.2.0; folded in #26 (deferred findings of #17); merged in #31 |
| US-05 | Accept and print the optional recipe card fields rawMaterialCode, approverName, deviations and supersededBy (E3) | FR-20 | US-03 | done | #29 | CR-002 and FR-20 accepted (#33); formula-maker's US-14 depends on it; contract: RecipeCardInput, canon 0.3.0, a non-breaking change; template recipe-card v2; merged in #36 |
| E1 | P3 data model and contract 0.x | FR-01, FR-02, FR-03, FR-04, FR-06, FR-07, FR-08, FR-09, FR-10, FR-12, FR-13, FR-16, FR-18, FR-19, FR-20 | – | done | #8 | derived for FR-05, which FR-20 replaces (CR-002) |
| T-01 | Derive the data model and contract 0.x from the domain model, the requirements and the sources | FR-01, FR-02, FR-03, FR-04, FR-06, FR-07, FR-08, FR-09, FR-10, FR-12, FR-13, FR-16, FR-18, FR-19, FR-20 | – | done | #9 | af-derive-model; merged in #15; derived for FR-05, which FR-20 replaces (CR-002) |
| E2 | Backend: authentication, roles and report access | – | E1 | dropped | – | merged into US-02 of E3: US-01 has no operation of its own (product owner 2026-12-09) |
| US-01 | Authenticate consumers with client credentials and enforce a role per operation (E2) | – | E1 | dropped | – | merged into US-02 (product owner 2026-12-09) |
