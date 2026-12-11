
## Sources *(mandatory)*

**Jira**: [KEY of the Jira intake ticket the work comes from, or –]

<!--
  ACTION REQUIRED: the **Jira** line names the Jira intake ticket(s) the work comes from:
  when the spec's issue starts with `From #N` and intake issue #N holds the marker
  `jira:start KEY`, write that KEY (several: comma-separated); otherwise `–`. With
  `external-tracker: jira` in .factory/factory.yaml, CI `Spec artefacts` fails a missing
  line, the placeholder or a key outside `jira.project` (core FR-57, ADR-0079).

  ACTION REQUIRED: list every source this spec relies on, one row each.
  Source: a source material SRC-NN@vN, an issue #N, FR-NN / NFR-NN / ADR-NNNN,
  a roadmap item E<n> / US-NN, or an external URL.
  Reference: the section, version, commit SHA or date.
  Replace the placeholder row. If the spec relies on nothing beyond its issue,
  replace the table with one line: None – <reason>.
  CI `Spec artefacts` fails on an empty section or the placeholder row.
-->

| Source | Reference | Used for |
|---|---|---|
| [SRC-NN@vN, #N, FR-NN, ADR-NNNN or URL] | [section, version, SHA or date] | [what this spec takes from it] |
