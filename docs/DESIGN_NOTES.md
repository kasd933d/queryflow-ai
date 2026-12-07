# Design notes — references, principles, and the direction we took

Two reference sites were studied in a real browser at desktop (1440×900) and narrow widths.
This file records **observations and principles only**. No code, copy, logo, imagery or asset
from either site is reused in QueryFlow AI — the references are used the way a mood board is.

## 1. Nether Inc. — https://nether.co.jp/

**What it is.** A company site built as one quiet, single-column page.

**Layout.** Everything fits in one viewport: a full-bleed background scene, a thin top bar of
utility controls (language toggle, an optional camera reflection, a train-sound switch), then one
left-aligned column of content: a name, and a definition list of five rows (`Founded`,
`Representative`, `Business`, `Location`, `Contact`). No hero image, no cards, no sections, no
scroll. The column starts around a third of the way across and never fills the width — the empty
space is the composition.

**Type.** 16px Times New Roman, regular weight, white on near-black. Labels and values are the
same size; hierarchy comes from order and from the gap between rows, not from size or weight.
Latin and Japanese share one rhythm. No display face, no eyebrow labels, no letter-spaced
"designer" headings.

**Palette.** `#1d1f1f` — a near-black with a faint green cast, not pure black. Text is plain
white. The only colour in the page comes from the scene behind it (a warm train-interior glow),
which makes the neutrals feel intentional rather than grey.

**Spacing.** Row spacing is generous but not airy-cute: roughly one line-height between
definition rows, more than that above the block. Nothing is boxed; separation is whitespace only.

**Motion.** Almost none in the UI. The background does the moving (a passing train window), and
the controls are plain text toggles that change state instantly. Nothing animates on scroll.

**Interaction details.** EN / JA as two small words rather than a dropdown. Utility controls sit
in the top-right corner and are quiet enough to be ignorable. Focus states are visible outlines,
never glow.

**Take-aways.** Near-black + one warm light source; a definition-list as a first-class layout
device; hierarchy through space and order; no decorative containers.

## 2. Whitewood — https://whitewood.3dweblab.com/

**What it is.** A technical showcase: a real-time HDR interior rendered in the browser, with
editable PBR materials, lighting presets and a roaming mode.

**Layout.** The 3D canvas is the page — full-bleed, behind everything. All UI floats on top as
small, quiet panels: an intro card anchored bottom-left, a step pager (`1/5 FLOOR MATERIAL`)
bottom-centre, material swatch groups with names, a dial-style slider reading `0.00 m`, and a
top-right `TECHNICAL SHOWCASE` mark. The scene is never framed by a border or a card; the panels
are.

**Type.** Roboto at 12px for almost everything, 14px uppercase for the wordmark and section
labels. Wide buttons with 22px horizontal padding, 4px radius, black at 32% opacity over the
scene. Labels are lowercase and verb-like (`start`, `revert`, `confirm`, `click to edit`). The
typography is deliberately plain so it never competes with the render.

**Palette.** The scene supplies the colour: warm wood, concrete, silk, and night presets. The UI
is colourless — white cards, black text, translucent black buttons, thin icons.

**Spacing.** Panels sit close to the edges with even margins, and each panel breathes internally
(22px padding). The scene gets the middle of the screen and is left unobstructed.

**Motion.** Slow, continuous, physical: camera drift, exposure adaptation as you look at bright
surfaces, eased transitions between material presets, a subtle pointer parallax. Nothing bounces
or springs. The loading screen is a percentage, not a spinner.

**3D techniques (observed, not copied).** Real-time PBR with an HDR environment for reflections,
a single dominant light that can be re-aimed, screen-space effects (bloom/blur/DOF feel), and a
progressive load that shows a percentage before enabling `start`. Rendering is paused when the
experience is not active (`start` is a gate).

**Take-aways.** One immersive layer, everything else whisper-quiet; translucent neutral panels;
plain micro-type; slow physical motion; an explicit gate before heavy rendering begins.

## 3. Direction: calm editorial minimalism + one tasteful 3D layer

The product is a workspace people read and type in all day, so Nether carries the layout and the
chat surface, and Whitewood contributes exactly one thing: a restrained, slow 3D layer on the
signed-out screen, where there is nothing to read and nothing to be fast at.

Concretely, for QueryFlow AI:

- **Near-black with a green cast** in dark mode (`#0d0f0e` / panels `#151817`), warm paper in light
  mode (`#f4f2ec`), one warm sand accent (`#d8b98a` dark, `#6b4d22` light). Semantic colours
  (success / warning / danger) are desaturated so they read as information, not alarm.
- **Two typefaces**: `Instrument Serif` for display lines only (the signed-out headline and the
  empty-state prompt), and the system UI sans for everything else, so the interface stays quiet.
  `JetBrains Mono` carries SQL, schemas, parameters and timings — the places where a monospace
  face is functional.
- **Hairlines instead of shadows.** 1px borders at 10% opacity, 12–14px radii, no drop shadows on
  panels. Depth comes from surface tone steps, as on both references.
- **A definition list** on the signed-out screen (what it does, what it will never do) — borrowed
  structurally from Nether, written in our own words.
- **Motion is physical and slow**: 400–600 ms eased reveals for messages, a fade for result tables,
  an expanding SQL panel, a drifting background gradient. All of it collapses to nothing under
  `prefers-reduced-motion`.
- **The 3D layer** is a slowly rotating wireframe icosahedron ("data cube") inside a sparse
  particle field, with a soft pointer parallax — a quiet nod to Whitewood's drifting camera, built
  from three.js primitives and no assets at all. It is lazy-loaded, capped at 1.5× pixel ratio,
  paused when the tab is hidden, and switched off entirely on small screens, low-core devices, when
  WebGL is missing, or when reduced motion is requested (a CSS gradient sits underneath it always).
