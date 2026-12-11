---
name: af-handoff
description: "End a session without losing decisions: record each one where it belongs, then write a short handoff for the next session outside the repository. Use when a session ends, the context is long, or the maintainer asks for a handoff."
license: "MIT (adapted from mattpocock/skills; see LICENSE.txt)"
metadata:
  author: ai-factory-core
  upstream: "https://github.com/mattpocock/skills (handoff)"
  upstream-commit: bbadaa631c37af594e5a05c9cefacd9956136b18
---

# af-handoff

Durable decisions live in the repository; the handoff carries only the transient
state of the work (core FR-45). It is never committed.

## Steps

1. **Sweep the decisions.** List every decision made in this session and its
   durable home:
   - architecturally significant → an ADR (`af-adr` skill);
   - a requirement → the register (`af-requirements` skill);
   - feature-scoped → `## Clarifications` of the feature's `spec.md`; before
     the spec exists, the grounded input of `af-grilling` goes into the
     handoff, and you offer to post it as a comment on the issue (only on the
     maintainer's yes);
   - progress → the checkboxes of `tasks.md`;
   - a lean change → its pull request description.

   Record the missing ones now, and ask the maintainer where a decision belongs
   when it is unclear. A closed spec directory is immutable; its follow-ups go to
   `docs/` or a new issue. Done when every decision on the list points to a
   recorded place.
2. **Write the handoff** to the OS temporary directory (`$TMPDIR`, else `/tmp`;
   `%TEMP%` on Windows), named `handoff-<repository name>-<YYYY-MM-DD-HHmm>.md`,
   outside the working tree. Contents:
   - the goal and where the work stands (branch, issue, pull request, last
     commit);
   - the next step, and open questions with the recommended answers;
   - the artefacts to read, by path or URL, instead of their contents;
   - the skills the next session should load;
   - a ready prompt for the next session.

   Redact secrets and personal data.
3. **Keep the claim.** A handoff pauses the work: the issue stays assigned and its
   Jira ticket stays In Progress (core ADR-0109). Only when the maintainer says the
   item is abandoned – nobody will finish it from this branch – remove the claim
   (`gh issue edit <N> --remove-assignee @me`) and say so in the handoff. Done when
   the handoff says whether the claim stays.
4. **Report** the handoff path and the decision list from step 1 to the
   maintainer. When the next session focuses on something named by the
   maintainer, tailor the handoff to it.
