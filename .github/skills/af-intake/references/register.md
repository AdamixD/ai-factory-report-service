# Source register format (`docs/sources/README.md`)

One table, one row per version, appended at the end (`merge=union`):

```markdown
| ID | Version | Title | File | Lang | SHA-256 | Status | Supersedes | Received |
|---|---|---|---|---|---|---|---|---|
| SRC-01 | v1 | Karta receptury | SRC-01-formula-sheet/v1/original.docx | pl | 3f2a… | superseded | – | 2026-12-01 |
| SRC-01 | v2 | Karta receptury | SRC-01-formula-sheet/v2/original.docx | pl | 9b0c… | current | SRC-01@v1 | 2026-12-03 |
```

| Column | Rule |
|---|---|
| ID | `SRC-NN`, the next free number on the current `develop`; never reused |
| Version | `v1`, `v2`, …; a new version is a new row |
| Title | as the document names itself, in its language; no `\|` |
| File | `SRC-NN-<slug>/vN/original.<ext>`; one slug per ID |
| Lang | `pl`, `en` or `mixed` |
| SHA-256 | of the original, 64 lower-case hex digits |
| Status | `current` (at most one per ID), `superseded` (a later version exists), `withdrawn` (no longer applies; set on the product owner's word) |
| Supersedes | `–`, or the `SRC-NN@vN` this version replaces |
| Received | `YYYY-MM-DD` |

Each version directory holds exactly one `original.<ext>` and, for converted types,
`content.md`. Nothing else lives in `docs/sources/` apart from `README.md` and the
git-ignored `incoming/`, a drop folder that `archive.py` empties: the router holds
new work while it has a file (gate `incoming-sources`).

**Citations** in requirements, specs, the glossary and acceptance records:
`SRC-NN@vN §<section>`, where the section is a heading or numbered section of the
original. A citation of a `superseded` version stays valid: it records what was
decided from that version.

**Language exception** (core ADR-0023): the original and `content.md` keep their
language; register rows except Title, and everything derived, are in English.

CI `Sources` fails on: a malformed row, a repeated (ID, version), one ID with two
slugs or two `current` rows, a hash that differs, a missing or extra original, an
unregistered file, an unknown citation, a file over 25 MB, or a `Supersedes`
pointing to no row of the same ID.
