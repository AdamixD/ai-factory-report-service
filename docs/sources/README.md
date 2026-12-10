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
| SRC-02 | v1 | Wymagania niefunkcjonalne – serwis raportów | SRC-02-non-functional-requirements/v1/original.md | pl | 8ad49d926a5c5da94fe07e4186702a4db980a6bc4ebd544175d00427e1bee3fa | superseded | – | 2026-12-09 |
| SRC-03 | v1 | formula-sheet.sample.json | SRC-03-formula-sheet-sample/v1/original.json | pl | 42c3a301945a903828cc3f53f8663eaa0c92c10f48d50c252472bdcd0be308b3 | current | – | 2026-12-09 |
| SRC-04 | v1 | bom.sample.json | SRC-04-bom-sample/v1/original.json | en | ca41a26d5b317014d9e97d833d2b9f3867fef059bd9ae9d2d112d0b4779dea54 | current | – | 2026-12-09 |
| SRC-05 | v1 | WZÓR – karta receptury | SRC-05-recipe-card-reference/v1/original.pdf | pl | e97fc41035c0343a14ad1798273eb6b7f386e5a991aa4187808affefcb8dd9e4 | current | – | 2026-12-09 |
| SRC-06 | v1 | BOM – wzór | SRC-06-bom-reference/v1/original.csv | pl | 77bc44e599f56b78cb7b2cedccc7854898b14dec29735adb4996dfac6b3cd483 | current | – | 2026-12-09 |
| SRC-02 | v2 | Wymagania niefunkcjonalne – serwis raportów | SRC-02-non-functional-requirements/v2/original.md | pl | 9aeebb9f32aaaff59e30c84ac8c41d4e98eb1e62d71fda8aaa6ff08641dd8a22 | current | SRC-02@v1 | 2026-12-10 |
