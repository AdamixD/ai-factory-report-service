---
name: af-intake
description: "Archive a source material (document, e-mail, spreadsheet, API collection, image) from the product owner or a customer as versioned evidence in docs/sources/. Use when material is attached or pointed to in the chat, dropped into docs/sources/incoming/, or a new version of an archived source arrives."
metadata:
  author: ai-factory-core
  scope: "kind:product"
---

# af-intake

`docs/sources/` keeps what the team received, byte for byte, as **evidence** that
requirements, prototypes and acceptances cite as `SRC-NN@vN §<section>` (core FR-12,
core ADR-0023). The register `docs/sources/README.md` has one row per version; its
format is in [references/register.md](references/register.md). CI `Sources` checks
every hash, file and citation.

Talk to the product owner in their language. Originals and `content.md` stay in the
original's language: they are data in another language, which keeps its language
(the constitution's language rule).

## Steps

1. **Get the original bytes.**
   - A path in the chat (an attached or dragged file): use that file.
   - A file in `docs/sources/incoming/`: use it.
   - Only content (pasted text, an attachment you can read but have no path to):
     ask the product owner to save the original file into
     `docs/sources/incoming/` and stop. Evidence is the original file; a copy you
     write from what you read is a paraphrase.

   Done when you hold a path to the original file.
2. **Screen for secrets.** Read the file (or its converted text) for passwords,
   tokens, API keys, private keys and connection strings. On a hit, write nothing,
   name the line or field without repeating the value, and ask for a version
   without it: a committed secret stays in git history. Personal data in business
   material (names, e-mail addresses, phone numbers) is archived as received.
   Done when the file is clean or intake has stopped.
3. **Identify it.** Read the register. Decide:
   - **new source or new version**: the same document again (same title, an
     updated draft, "v2", a reply in the same thread) is a new version of its
     `SRC-NN`; ask the product owner when unsure;
   - **title** in the original's language as the document names itself;
   - **lang**: `pl`, `en`, or `mixed` when both carry content;
   - **slug** (new source only): short, lower-case ASCII, in English.

   Done when each value is decided.
4. **Archive.** From the repository root, with `scripts/archive.py` in this
   skill's directory:
   ```bash
   python3 <skill>/scripts/archive.py --file <path> --title "<title>" --lang <lang> --slug <slug>
   python3 <skill>/scripts/archive.py --file <path> --title "<title>" --lang <lang> --new-version-of SRC-NN
   ```
   It picks the next ID or version, copies the file, computes SHA-256, appends the
   row, marks the previous version `superseded`, deletes the file when it was in
   `docs/sources/incoming/` (`"removed"`), and prints JSON with the version
   directory. It refuses a file whose SHA-256 is already registered and names that
   citation: the material is archived already, so cite it and delete the duplicate
   from `incoming/`. Done when it prints `"ok": true` and `incoming/` holds no file
   you archived.
5. **Write `content.md`** in the version directory, by type:

   | Original | `content.md` |
   |---|---|
   | PDF, DOCX, XLSX, PPTX | `uvx --from 'markitdown[pdf,docx,xlsx,pptx]==0.1.9' markitdown original.<ext> -o content.md` |
   | EML | `python3 <skill>/scripts/eml_to_md.py original.eml > content.md`; archive attachments that matter as their own sources |
   | PNG, JPG and other images | your description, starting with `> Description by the agent, not a transcription.`, then `## Visible text` with every readable word verbatim |
   | JSON (incl. Postman), CSV, Markdown, plain text | none: the original is readable as it is |

   Run MarkItDown with only the options above: it then works offline. A PDF that
   yields no text is a scan: delete the empty `content.md`, keep the original, and
   ask the product owner for a version with text. Leave the converted text as the
   converter wrote it, in its language. Done when `content.md` exists for every
   type that gets one.
6. **Verify**: `python3 scripts/ci/check_sources.py`. Done when it passes.
7. **Report** to the product owner: the citation (`SRC-NN@vN`), what the material
   covers in two or three sentences, and for a new version what changed against
   the previous one and which requirements cite the previous version
   (`grep -rn "SRC-NN@v" docs specs`). Requirement changes go through the
   `af-requirements` skill.
