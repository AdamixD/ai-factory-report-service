# Source materials

Documents from outside the team (product owner, customers, suppliers) kept as
evidence. The `af-intake` skill archives them; nobody edits this register or the
files by hand.

- One directory per source and version: `SRC-NN-<slug>/vN/original.<ext>` (the
  bytes as received) and, for readable formats, `content.md`.
- **Language exception**: originals and `content.md` stay in the original's
  language (Polish, English or mixed). Everything derived from them – requirements,
  glossary, specs, code – is in English and cites `SRC-NN@vN §<section>`.
- A new version is a new row `vN+1` with `Supersedes`; the previous row becomes
  `superseded`. `withdrawn` marks a source that no longer applies.
- `incoming/` is a drop folder for files that could not be copied from the chat;
  it is git-ignored.
- CI (`Sources`) checks every hash, that every file is registered, that every
  cited `SRC-NN@vN` exists and that no file exceeds 25 MB.

| ID | Version | Title | File | Lang | SHA-256 | Status | Supersedes | Received |
|---|---|---|---|---|---|---|---|---|
| SRC-01 | v1 | Legacy reports (DocGen 1.x) | SRC-01-docgen-legacy-api/v1/original.json | en | be6a128c32a623105c2a8ee18b9330feebec90adc46d9ae6372178719a1e6f41 | current | – | 2026-12-09 |
| SRC-02 | v1 | Wymagania niefunkcjonalne – serwis raportów | SRC-02-non-functional-requirements/v1/original.md | pl | 8ad49d926a5c5da94fe07e4186702a4db980a6bc4ebd544175d00427e1bee3fa | current | – | 2026-12-09 |
| SRC-03 | v1 | formula-sheet.sample.json | SRC-03-formula-sheet-sample/v1/original.json | pl | 42c3a301945a903828cc3f53f8663eaa0c92c10f48d50c252472bdcd0be308b3 | current | – | 2026-12-09 |
| SRC-04 | v1 | bom.sample.json | SRC-04-bom-sample/v1/original.json | en | ca41a26d5b317014d9e97d833d2b9f3867fef059bd9ae9d2d112d0b4779dea54 | current | – | 2026-12-09 |
