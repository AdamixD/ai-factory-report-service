# UI patterns – what a reviewer looks for on the screenshots

Adapted from Impeccable (https://github.com/pbakaus/impeccable), tag `skill-v4.12.0`, commit
`e8bb44356318379e054dc61c46b1340060945d4f` (2026-11-28), Apache License 2.0
([LICENSE-impeccable.txt](LICENSE-impeccable.txt)): `crates/live/assets/antipatterns.json` (blob
`d0eb4b95`) and `skill/reference/critique-rubric.md` (blob `525c60a3`).

**Modified by ai-factory-core (core spec 061, core ADR-0037):** only the anti-patterns that lint, the
locked catalogue or the end-to-end scan cannot decide are kept, rewritten for screens built
from the catalogue blocks; the cognitive-load checklist and Nielsen's heuristics are kept as
review questions without the 0–4 score; personas are replaced by the users named in
`docs/product.md`; severities follow `axis-ui.md` (at most P2 unless a `UX-…` or E rule is
broken). Impeccable is not a dependency of core or products, and its name is not used for the
organisation's standard. Already enforced elsewhere (not listed here): gradients, CSS animation
classes, `transition-all`, side stripes, letter spacing and line height overrides, justified
text, clip-path shapes and a card in a card (lint, `eslint.rules.test.ts`); palette, fonts,
text sizes, shadows and contrast (the theme, the token lint and the token tests); broken
images, skipped headings and page errors (the axe scan and `e2e/state.ts`).

## Anti-patterns (judge on the screenshots)

Each item: the look, then the fix to propose. Cite the `UX-…` or E rule when the item also
breaks one; otherwise the finding is at most P2 and cites `ui-patterns/<id>`.

### Layout and spacing
- `monotonous-spacing` – one spacing value everywhere, no rhythm: related items should sit
  closer than separate groups (E4).
- `cramped-padding` – text close to the edge of a bordered or filled container: inset it.
- `heading-rhythm` – a heading as close to the block above as to its own content: more space
  above the heading than below.
- `edge-flush-cards` – content cut at the edge of a scroller or tab panel: same inset on
  both sides.
- `text-overflow` – content wider than its container, clipped or running into another box:
  let it wrap, constrain it, or make the scroll deliberate.
- `text-occlusion` – text painted under another element: give the layers room.
- `line-length` – lines of running text much wider than about 75 characters: constrain the
  text container.

### Typography and hierarchy
- `flat-type-hierarchy` – heading and body barely differ in size or weight: one clear step
  between page title, section title and body (DESIGN.md type scale).
- `oversized-h1` – a long sentence set at display size: smaller heading, tighter words.
- `all-caps-body` – sentences in capitals: capitals only for short labels.
- `gray-on-color` – grey text on a coloured surface: use the surface's foreground token.

### Template looks
- `icon-tile-stack` – a small rounded icon tile above every heading (the generated feature
  card): icon beside the heading or in flow.
- `hero-eyebrow-chip`, `kicker-above-heading` – a tiny uppercase label or pill above a heading:
  drop it; the heading carries its weight, a breadcrumb gives the location (UX-NAV-01).
- `numbered-section-labels` – sections numbered by small labels: let hierarchy show order.
- `repeated-container-text` – the same text three or more times in one card or panel: say it
  once.
- `content-hidden-at-rest` – content still invisible after the page settled (a reveal that
  never ran): visible by default.

### Copy
- `marketing-buzzword` – "streamline", "empower", "next-generation" and the like: say what
  the screen does (UX-TEXT-02).
- `theater-slop-phrase`, `aphoristic-cadence` – "security theater", "Not a tool. A platform.":
  plain statements (UX-TEXT-02).
- `em-dash-overuse` – dashes in most sentences of a text: commas, colons, full stops.

## Cognitive load (questions per screen)

For the primary task of each user story's screen:

1. **Single focus** – can the user finish the task without competing elements?
2. **Chunking** – is information in small groups (about four items)?
3. **Grouping** – are related items visibly together (proximity, a section, a surface)?
4. **Hierarchy** – is the most important element obvious at a glance?
5. **One decision at a time** – does the screen ask for one decision before the next?
6. **Few choices** – about four visible options at a decision point; the rest in a menu (one
   primary action, one or two secondary, UX-ACT-01).
7. **Working memory** – does the user need to remember something from another screen?
8. **Progressive disclosure** – is complexity shown only when needed?

Two or more "no" answers on one screen are a finding (P2, or P1 when the user story's
acceptance scenario cannot be done comfortably).

## Heuristics (questions per screen)

Nielsen's ten usability heuristics, as questions; cite `heuristic <n>`:

1. **Visibility of system status** – loading, saving, success and the current location shown?
2. **Match with the real world** – the users' words (`docs/product.md`, the glossary), natural
   order?
3. **User control and freedom** – a way back, cancel, undo where a mistake is likely?
4. **Consistency and standards** – the same action looks and works the same everywhere (the
   blocks)?
5. **Error prevention** – confirmations for irreversible actions, constraints instead of
   errors?
6. **Recognition rather than recall** – options visible, context kept on screen?
7. **Flexibility and efficiency** – keyboard paths and sensible defaults for frequent users?
8. **Aesthetic and minimalist design** – nothing that competes with the task (E4, E9, E10)?
9. **Help users recover from errors** – plain messages that say what to do next (UX-FORM-02,
   UX-STATE-04)?
10. **Help and documentation** – hint text where a format or a term needs it (UX-FORM-07)?
