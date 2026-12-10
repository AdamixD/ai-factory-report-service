# Architecture Decision Records

Format: MADR 4.0, one file per decision, `ADR-NNNN-kebab-title.md`. The `af-adr`
skill writes them.

- Frontmatter: `status`, `date`, `decision-date`, `deciders`, `supersedes`, `superseded-by`.
- A new ADR is `proposed`; only the owner changes its status.
- Numbers are the next free number (`python3 scripts/next_id.py --kind ADR`: `develop` and every open pull request) and are never reused. Decisions are not rewritten – a new ADR supersedes the old one.
- CI (`Document IDs`) checks that numbers are unique and that this index lists every ADR with its current status.

| ADR | Title | Status | Refined by |
|---|---|---|---|
| [ADR-0001](ADR-0001-render-pdf-reports-with-weasyprint-and-versioned-html-templates.md) | Render PDF reports with WeasyPrint and versioned HTML templates | accepted | ADR-0002 |
| [ADR-0002](ADR-0002-generate-reports-asynchronously-with-a-postgresql-queue-and-a-worker-process.md) | Generate reports asynchronously with a PostgreSQL queue and a separate worker process | accepted | – |
| [ADR-0003](ADR-0003-share-the-request-limit-counters-between-api-replicas-in-postgresql.md) | Share the request limit's counters between API replicas in PostgreSQL | accepted | – |
