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
