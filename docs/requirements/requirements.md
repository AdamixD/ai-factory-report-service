# Requirements register

Single register of functional (FR) and non-functional (NFR) requirements. The
`af-requirements` skill maintains it.

Rules:
- IDs are never reused. A changed requirement gets a new row; the old row becomes `deprecated (→ FR-NN)`.
- New rows are appended at the end of their table, with the next free ID (`python3 scripts/next_id.py`: `develop` and every open pull request).
- Acceptance criteria use EARS (`WHEN … THE SYSTEM SHALL …`, `IF … THEN …`, `WHILE …`).
- Status flow: `proposed → accepted → implemented → verified`, or `deprecated (→ ID)`.
- Source cites a source material as `SRC-NN@vN §<section>` (`docs/sources/README.md`).
- Changes after the baseline are change requests `CR-NNN` in `changes.md`; Source cites them.
- CI (`Document IDs`) rejects duplicate IDs; CI (`Sources`) rejects citations of unknown sources.

## Functional requirements

| ID | Requirement | MoSCoW | Phase | Acceptance criterion (EARS) | Source | Status |
|---|---|---|---|---|---|---|

## Non-functional requirements

| ID | Requirement | MoSCoW | Phase | Acceptance criterion (EARS) | Source | Status |
|---|---|---|---|---|---|---|
