# Report Service

One API that turns a consumer product's data into a finished, versioned report (PDF or CSV),
so that no product needs reporting code of its own.

## Problem
The legacy DocGen 1.x service is switched off on 31.03.2027, and its consumers must migrate to a
new API by then (SRC-02@v2 §6.1). DocGen generates synchronously and slowly: a 12-page recipe
card takes 8–12 s (SRC-01@v1), and recipe cards with a stability annex run to 10–15 pages, too
long to wait for in one request (SRC-02@v2). Today each product that needs a report either
calls DocGen or builds the report itself (grilling session 2026-12-09).

## Users
| User | Goal | Their words |
|---|---|---|
| Formula creator (formula-maker), used by R&D | gets the recipe card of a formula version | "karta receptury" (SRC-02@v1), "recipe card" (SRC-01@v1) |
| Razor configurator (blade-maker), used by Product Engineering | gets the bill of materials of a configuration | "zestawienie materiałowe" (SRC-02@v1), "BOM" (SRC-01@v1) |
| Report service team | maintains the report templates and their versions | – |

The users are API consumers; the product has no user interface.

## North Star and input metrics
- North Star: the share of report requests served by this service instead of DocGen, measured
  weekly until 31.03.2027.
- Inputs: p95 generation time; share of requests completed without an error; number of
  connected consumers.

## Goals
- G-1 Every consumer of DocGen 1.x has migrated to this service before 31.03.2027.
- G-2 Every product gets a finished, versioned report (PDF or CSV) through one API, without
  reporting code of its own.
- G-3 Report output matches the agreed reference layouts (SRC-05@v1, SRC-06@v1).

## Scope
- Overriding principle: the service renders reports and holds no domain rules of its
  consumers. The consumer that owns a rule computes its business values (masses, shares,
  BOM values and totals, the allergens to declare); the service only checks that what it
  received is consistent and formats the result. Rules then live in one product only, and the
  service stays shared by all (grilling session 2026-12-09).
- The recipe card in PDF and the bill of materials in CSV, in Polish, laid out by the service
  to match the reference layouts; one input schema per report type, based on the consumers'
  documents (SRC-03@v1, SRC-04@v1).
- Creating a report accepts it and returns its ID at once; the service renders it asynchronously,
  and the consumer reads its state and downloads the file once it is available (SRC-02@v2 §1.1,
  CR-003).
- A template registry maintained by the service team; a new template version applies to new
  reports.
- One credential per consumer for every operation: OAuth2 client credentials of the identity
  provider, with a role per report type and request limits per consumer (CR-001).

## Non-goals
- A user interface, for consumers or for template management: the team manages templates in
  the service.
- A compatibility layer for DocGen 1.x requests: consumers migrate to the new API.
- Sign-in of people (SSO): only applications call the service (SRC-02@v1 §3.1); API keys are
  not used either, as core guardrails GR-AUTH-003 and GR-AUTH-004 require (CR-001).
- Business calculations of the consumers' domains: batch masses, quantum satis, BOM values
  and totals, the selection of allergens by threshold.
- Reports in other languages: the first release is Polish only.
- XLSX in the first release: it is a later, low-priority requirement (SRC-02@v1 §7.1).

## Constraints
- Repository visibility: public (pilot, fictitious data only; core ADR-0046).
- Data: formula compositions are trade secrets: the service never logs request contents or
  report data (SRC-02@v2 §3.3); it keeps a report's input only until the report is rendered or
  fails (CR-003). A recipe card may carry the approver's name when the consumer
  sends it (CR-002), so a stored report file may hold an employee's personal data for its 7
  days (CR-003); without it the card leaves the approver line for a signature (SRC-05@v1).
- Platform: a FastAPI backend (stack `fastapi`) on Azure through ai-factory-core's deployment
  (core US-31), with Microsoft Entra ID as the identity provider (E5 grilling, #56); no cloud
  deployment until the maintainer lifts his constraint of 2026-12-08.

## Links
- Requirements: `docs/requirements/requirements.md` (an FR may cite its goal G-n in its Source).
- Roadmap: `docs/roadmap.md`. Glossary: `docs/GLOSSARY.md`.

## Sources
- SRC-01@v1 – Legacy reports (DocGen 1.x); SRC-02@v1 and SRC-02@v2 (which supersedes v1) –
  Wymagania niefunkcjonalne – serwis raportów; SRC-03@v1 – formula-sheet.sample.json;
  SRC-04@v1 – bom.sample.json; SRC-05@v1 – WZÓR – karta receptury; SRC-06@v1 – BOM – wzór;
  grilling sessions 2026-12-09 and 2026-12-10 (CR-003).
