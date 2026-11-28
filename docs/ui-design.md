# Continuum — Editorial interface design

The updated interface treats organizational memory like a living archive, not a
grid of dashboards. It retains the original workflows and evidence boundaries
while giving them a unified visual identity.

## Design direction

- **Typeface:** Newsreader for large editorial headings and key decision values;
  Manrope for navigation, controls and body copy; IBM Plex Mono for identifiers
  and metadata. All fonts are bundled locally for the offline release.
- **Palette:** warm paper `#F6F5EF`, ink `#252B25`, forest `#2B5139`, dark
  navigation `#252E27`, pale chartreuse `#DFEEBD` and vermilion `#B54C32` for
  emphasis. Status colors communicate approval, ambiguity and errors.
- **Composition:** hierarchy through typography, whitespace and horizontal
  rules, with a single prominent input or active decision where appropriate.
  The visual mark and custom archive illustration suggest interconnected
  revisions without decorative gradients or unrelated images.
- **Interaction:** localized hover/press transitions, keyboard quick switch,
  graph zoom, message sending with Enter and Shift+Enter for multiline input,
  source previews and shared project/time context. Reduced-motion preferences
  continue to be respected.

References informed the visual principles rather than copying a single product:
[Awwwards' editorial and Swiss typography examples](https://assets.awwwards.com/awards/gallery/2023/07/HOT-RIGHT-NOW-BOOK-2023.pdf),
[Pinterest's warm neutral palette guidance](https://guide.pinterest.com/design/apothecary-brand-colours/)
and [editorial typography guidance](https://guide.pinterest.com/design/romie-font-alternative/).

## Implementation

`ui/tokens.css` defines the foundational color/type tokens; `ui/editorial.css`
is the shared editorial presentation layer, loaded after the workspace styles.
`ui/MemoryIllustration.tsx` is a lightweight native SVG. The new
`features/workspace/QuickSwitch.tsx` supports mouse and keyboard navigation
to authorized projects and workspace views. Graph zoom is a bounded presentation
control; it does not change the underlying authorized data.

Sign-in labels, submission controls, source-preview focus, role behavior, dates,
API contracts and the deterministic resolution engine are unchanged. Chat keeps
the explicit Gemini consent behavior. The compact mobile navigation retains
full accessible labels and supports narrow layouts.

## Verification

The public landing page uses the same editorial identity, with responsive
navigation, a timeline-controlled archive illustration and three interactive
product previews. These examples use fictional records embedded in the frontend,
never authenticated workspace data. The live connector authorization pilots are
explicitly distinguished from future record synchronization. The production server serves `/`, `/login` and
`/app` while retaining real API and asset 404 responses.

The browser regression includes desktop and 320px mobile screenshot capture,
keyboard navigation, graph zoom/reset, source preview, conversation and
existing date/role/race/authorization cases. `make check`, `make test`,
`make check-contracts` and `make build` verify the integrated application.
Rebuild the offline release after the design and conversational changes are
committed.
