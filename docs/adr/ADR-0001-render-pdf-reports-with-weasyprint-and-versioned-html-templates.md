---
status: accepted
date: 2026-12-09
decision-date: 2026-12-09
deciders: maintainer
supersedes:
superseded-by:
refines:
---
# ADR-0001 Render PDF reports with WeasyPrint and versioned HTML templates

## Context and Problem Statement
report-service renders the recipe card in PDF (FR-01) in the layout of the reference SRC-05@v1
(FR-05, FR-07), in Polish with diacritics, within p95 < 3 s for reports of up to 5 pages
(NFR-01). The service team maintains the templates and their versions (docs/product.md, Scope;
BR-05, FR-16), and a new template version ships with a release of the service (T-01 grilling,
product owner 2026-12-09). The backend is the fastapi stack in a container image whose system
packages are listed with their licences in `api/system-packages.txt` and checked by core's
licence check. Which PDF engine, and in which form are templates kept?

## Decision Drivers
- The team changes a layout as a template file, reviewed in a pull request, not as layout code.
- Each template version is a fixed, comparable artefact (FR-16: a report records its version).
- Polish text renders correctly (DejaVu Sans covers the diacritics).
- Generation stays within NFR-01 for up to 5 pages, synchronously (P0b decision 5b).
- Licences acceptable in the image and passing core's licence check.

## Considered Options
1. WeasyPrint with Jinja2 HTML/CSS templates
2. ReportLab (layout as Python code)
3. fpdf2 (layout as Python code)

## Decision Outcome
Chosen option: "1", because a template is then an HTML/CSS file the team versions and reviews
like any document, and CSS paged media gives the footer and page numbers of SRC-05@v1 directly.

- PDF reports are rendered by WeasyPrint from Jinja2 templates in
  `api/app/templates/<template>/v<N>/` (recipe-card v1 first); the current version is the highest
  number, and the report records it (FR-16).
- The font is DejaVu Sans, shipped in the image; no font is fetched at run time.
- The libraries WeasyPrint needs (Pango, HarfBuzz and their dependencies) are system packages of
  the image, each listed in `api/system-packages.txt` with its licence and reason.
- CSV reports (FR-02) need no engine and are written by the standard library.

### Consequences
- Good: layout changes are diffs of HTML/CSS; versions are directories.
- Good: CSS paged media covers the footer, page counters and page breaks of long cards.
- Bad: the image grows by the Pango stack; its LGPL libraries are linked dynamically and listed.
- Bad: rendering is slower than ReportLab for very large documents; NFR-01 covers only up to 5 pages.

### Confirmation
- `api/system-packages.txt` lists every new system package with its licence; core's licence
  check (CI `API dependency audit`) and the image smoke pass.
- A test renders the recipe card of SRC-03@v1's data with template recipe-card v1 and checks its
  text against SRC-05@v1 (US-02); a timing test keeps a 5-page card under 3 s.

## Pros and Cons of the Options

### 1. WeasyPrint with Jinja2 HTML/CSS templates
- Good: templates are files; HTML/CSS is widely known; paged media for footers and page numbers.
- Good: BSD-licensed Python package; Jinja2 escapes the consumer's text by default.
- Bad: needs Pango/HarfBuzz in the image (LGPL, dynamic).

### 2. ReportLab
- Good: pure Python, BSD, no system packages; fast; precise placement.
- Bad: the layout is Python code, so a template version is code, harder for the team to review as a layout.

### 3. fpdf2
- Good: pure Python, small.
- Bad: LGPL; the layout is code; weaker table and page-break support for long compositions.

## More Information
- Related: FR-01, FR-05, FR-07, FR-16, NFR-01, BR-05; roadmap US-02 (#17), E3 (#16).
- Decided by the product owner (coordinator) on 2026-12-09 as option 1a of the US-02 grilling;
  the status changes only on the maintainer's instruction.
- Accepted by the maintainer on 2026-12-09 in the US-02 session (recorded in #23; this note
  follows from the deferred review finding R4-2 of #17, #26).
