# Roadmap – report-service

## Stage
- Current: P3
- Stages: P0a, P0b, P3, P4, P5
- Gate: P4 – the logical data model `docs/data-model.md` passes CI `Data model` and `contracts/openapi.yaml` 0.x is valid (af-derive-model)
- Done when: every Now item is done

## Now
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|
| E1 | P3 data model and contract 0.x | FR-01, FR-02, FR-03, FR-04, FR-05, FR-06, FR-07, FR-08, FR-09, FR-10, FR-11, FR-12, FR-13, FR-14, FR-15, FR-16, FR-18, FR-19 | – | ready | #8 | – |
| T-01 | Derive the data model and contract 0.x from the domain model, the requirements and the sources | FR-01, FR-02, FR-03, FR-04, FR-05, FR-06, FR-07, FR-08, FR-09, FR-10, FR-11, FR-12, FR-13, FR-14, FR-15, FR-16, FR-18, FR-19 | – | ready | #9 | af-derive-model; inputs docs/domain-model.md, SRC-01@v1, SRC-03@v1, SRC-04@v1 |

## Next
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|
| E2 | Backend: authentication, roles and report access | FR-12, FR-18, FR-19 | E1 | planned | – | CR-001 replaces FR-11, FR-14 and withdraws FR-15 |
| E3 | Backend: recipe card reports, download, metadata and retention | FR-01, FR-03, FR-04, FR-05, FR-07, FR-08, FR-09, FR-13, FR-16 | E2 | planned | – | – |
| E4 | Backend: bill of materials reports | FR-02, FR-06, FR-07, FR-08, FR-10 | E3 | planned | – | – |
| US-01 | Authenticate consumers with client credentials and enforce a role per operation (E2) | FR-12, FR-18, FR-19 | E1 | planned | – | – |
| US-02 | Create a recipe card in PDF from a recipe card input (E3) | FR-01, FR-05, FR-07, FR-08, FR-09, FR-16 | US-01 | planned | – | contract: POST /v1/recipe-cards |
| US-03 | Read a report's metadata and download its file until it expires (E3) | FR-03, FR-04, FR-12, FR-13 | US-02 | planned | – | contract: GET /v1/reports/{reportId}, GET /v1/reports/{reportId}/file |
| US-04 | Create a bill of materials in CSV from a bill of materials input (E4) | FR-02, FR-06, FR-07, FR-08, FR-10 | US-03 | planned | – | contract: POST /v1/bills-of-materials |

## Later
| ID | Item | FR | After | State | Issue | Notes |
|---|---|---|---|---|---|---|
| E5 | P5 delivery: target platform, availability and operations | – | E4 | needs-clarification | – | target platform not chosen yet (docs/product.md, Constraints); report files move from PostgreSQL to object storage with it (T-01); decide-at: P5 |
| E6 | Bill of materials in XLSX | FR-17 | E4 | deferred | – | Could; returns when a consumer asks for it (SRC-02@v1 §7.1) |
