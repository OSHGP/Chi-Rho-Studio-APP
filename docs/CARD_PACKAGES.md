# Card package author guide

> **Work in progress for the Chi Rho Studio prototype.**
>
> This guide describes the implemented card package contract and current
> examples. The built-in visual set and author workflow remain subject to
> local and cross-platform output testing.

## Purpose

Cards provide **readability and structure**. They may decorate the content panel,
border, corners, surface, texture, and shadow, but they do not position or resize
renderer-owned Scripture, lyrics, references, or Media content.

Church Themes provide colors and typography. Backgrounds provide atmosphere.
Scene Styles and the standard renderer decide placement and geometry.

## Current built-in foundation

The built-in Plain Panel establishes the dependable card baseline:

- predictable outer dimensions
- reliable theme-aware surface and text contrast
- restrained border and shadow
- no decorative geometry that consumes the text region

Simple Frame and Rounded Corner continue to use the same renderer-owned content
area. When **Fill entire edge** is active, the renderer forces square outer and
inner corners so a card package cannot create gaps at the selected viewport edge.
Soft Gradient provides the existing layered gradient surface. Frosted Glass
provides a separate translucent Theme-colored surface with backdrop blur. Linen
Card demonstrates broad, low-frequency texture that avoids fine streamed-video
shimmer. The current built-in set is **None**, **Plain Panel**, **Simple Frame**,
**Rounded Corner**, **Soft Gradient**, **Frosted Glass**, and **Linen Card**.
Soft Gradient retains the stable `soft_glass` ID; the display-name change does
not rename saved selections. Additional designs are appearance work rather than
requirements of the package-format contract.

## Scene Style preview

Settings → Appearance provides a shared live 16:9 preview above the Appearance
pages. It uses an isolated CEF standard-renderer session, the assigned Church
Theme, current Background, and unsaved card geometry. Installed decorations use
separate confined package origins rather than host CSS/scripts. Preview changes
do not mutate live Preview, OBS, or Presentation.

CRS also generates cached visual thumbnails for library lists and selectors.
These are rendered by CRS; the optional package `preview.png` asset remains
reserved and is not used as the current selector thumbnail. Missing built-in
thumbnails are generated during startup even when an older cache already exists.

Library Details uses a live isolated preview for Cards declaring Blur, Frost
Amount, or Ice Coverage so unsaved sliders can be judged immediately. Ordinary
Cards use a cached preview. If CEF preview services are unavailable, adjustable
Cards also fall back to the cached image; that image cannot show live tuning.

## Current shared contract

Until this guide is completed, use:

- [`SCENE_COMPONENT_PACKAGES.md`](SCENE_COMPONENT_PACKAGES.md) for manifests,
  installation, security restrictions, assets, CSS variables, and renderer hooks
- `docs/package_examples/double_border.chirho-card` for a small working package

Distribute a Card as one `.chirho-card` ZIP containing its manifest, stylesheet,
optional fragment/script/preview, and every image or font it needs. Keep those
assets package-local. The shared guide lists the current installer checks,
their limits, and a validation checklist; a successful install does not prove
that optional script requests are confined to the package. Review custom code
and test the installed package offline in an isolated workspace.

Built-in Card display names/descriptions are localized by Chi Rho Studio while their stable IDs remain unchanged. Imported package names/descriptions remain exactly as supplied by the package creator.

Card manifests may include optional creator-suggested `keywords` for library
filtering. Operators can add or replace Keywords locally from Details without
modifying the Card package itself, including for protected built-in Cards.

The final guide will document padding expectations, opacity, textures, corner decoration, fallback behavior, previews, and complete author examples.


## Frosted-glass surfaces

Soft Gradient (stable ID `soft_glass`) keeps the existing layered gradient
appearance. Frosted Glass (`frosted_glass`) is a separate renderer-native built-in Card
with a translucent surface, background blur, and a subtle double edge. These
Cards change the panel surface and decoration while CRS continues to own
panel size, position, text alignment, text size, Scripture/lyrics, and footer
content. A standalone concept's sample verse and layout are not part of the
Card package.

Use a readable translucent Theme-colored fallback surface before adding
`backdrop-filter` in an `@supports` rule. Check the result over both static and
animated Backgrounds, with dark and light Themes, and at small card sizes.
Backdrop blur can cost more than a flat translucent panel, so test it in the
actual CRS output. Avoid nearly transparent etched lettering as a default text
treatment; preserve the renderer's Theme text colors and contrast.

Frosted Glass now uses the existing bundled-only `native_renderer: true`
contract. Its manifest retains the stable ID, Blur/Frost capabilities and saved
defaults, while its appearance CSS lives in `templates/standard_renderer/index.html`.
No package stylesheet, fragment or script is loaded for this Card. Restored
states with old component URLs also use the app-owned appearance. The CSS
values, translucent fallback, double edge and Fill Edge behavior are preserved;
Framed Media retains its existing backdrop-filter overrides.

The built-in surface stays in the host renderer so it can blur the CRS
Background while Scripture/lyrics remain sharp. It cannot blur a separate OBS
camera source behind transparent CRS output.

This migration does not create a new native authoring API. The installer still
reserves `native_renderer` for bundled CRS components; installed and Guest
packages cannot claim it. Installed and Guest Cards must use confined HTML/CSS
with `render_mode: html_css`. Page scripts and unmarked prototype CSS packages
are rejected; rebuild them using [Double Border source](package_examples/double_border/) as a reference.
The bundled `frosted_glass` ID cannot be replaced by an installed Card.

## Theme contrast and automatic dimming

HTML Cards, including built-in and installed packages, supply their own Theme
surface and contrast. CRS suppresses its black background-dimming layer and
halo while an HTML Card is selected. The Card's own border and Theme shadow
remain. Applicable dimming controls are disabled for a selected HTML Card, but
the saved preference is retained for image Cards and the None Card.
Presentation applies the rule after resolving its fixed or Follow Scene Style
Card. A translucent Card must still be tested with light/dark Themes and its
intended Backgrounds; theme awareness alone does not guarantee readability.

## Optional glass controls

Cards may declare `capabilities.blur` and `capabilities.frost` to expose separate
0 through 100 sliders in Library Details -> Visual Defaults. Frosted Glass
declares both, with creator defaults `visual_defaults: {"blur": 50, "frost": 20}`.
Operator settings are stored in workspace metadata, preserving bundled assets.
Cards without these capabilities do not show the sliders.

CRS exposes Blur as `--crs-card-blur` (0 through 36 CSS pixels) and Frost Amount
as `--crs-card-frost` (0 through 1). Frosted Glass maps Frost Amount to surface
tint opacity; it does not add a grain texture. Blur zero keeps background details
sharp; Frost Amount zero removes the cloudy base tint. The no-blur fallback
retains a more opaque surface for readability. These values pass through scene
styles and fixed Presentation Card settings using the shared renderer.

Card Details places static **Chi Rho Studio** lettering behind the Card so the
operator can judge blur and tint independently. That reference belongs to the
preview, not the Card package. It is absent from cached thumbnails, live output,
Presentation, OBS, and saved service content. CRS continues to own text and Card
geometry; packages must not blur the Scripture or lyrics inside the Card.

## Optional Ice Coverage

A Card may also declare `capabilities.ice_coverage: true` and a creator default
`visual_defaults.ice_coverage` from 0 through 100 (default 50). Details shows an
independent **Ice Coverage** slider. CRS exposes the normalized value as
`--crs-card-ice-coverage` from 0 through 1. Cards without the capability do not
show it; Frosted Glass continues to expose only Blur and Frost Amount.

A package owns its ice artwork and reveal mask. The parked Frosted Ice DLC
prototype uses 0 for no ice, 50 for an edge-origin radial reveal around a clear center,
and 100 for full reach with permanent thin transparent trails in the artwork.
Coverage must not alter Blur or the Theme tint. Settings, isolated Details
preview, saved Scene Styles, fixed Presentation appearance, and portable
component metadata carry all three controls independently.

The Ice Coverage capability remains available, but the Frosted Ice prototype is
not a finished or published reference design. It reveals fixed artwork; it does
not simulate natural crystal growth or thickness. Further artwork work is parked.

## Saved defaults and output refresh

Library Details saves operator Visual Defaults separately from package assets.
The same values travel through Scene Styles, queued appearance snapshots, fixed
Presentation appearance, and portable component metadata. Existing queued
snapshots keep their captured values; changing a library default does not
rewrite every queued appearance.

Closing Settings after a saved Card or Background default changes shows the
output refresh notice. Use Refresh or the next take to apply the new output
appearance. Saving library defaults does not change the live output immediately.

## Image cards

Imported image Cards are separate from HTML/CSS Card packages. Bible/Hymn
Scene Appearance and fixed Presentation Card overrides offer **Cover** (default)
and **Stretch**, including Random image selections. Cover preserves proportions,
centers the image, and crops excess; Stretch changes proportions to fill the
Card. Each section stores its own choice; Follow Scene Style inherits the Scene
choice. Card images do not offer Contain. These controls do not change HTML
Card artwork or introduce a package capability.

## Card preset aspect ratios

Card presets describe percentages of the output canvas, not a fixed image
aspect ratio. On the **16:9 Bible/Hymn Preview and OBS canvas**, the current
renderer uses these dimensions when **Fill entire edge is off**:

| Card size | Position | Canvas width | Canvas height | Card width:height (approximate) |
| --- | --- | --- | --- | --- |
| Small | Any | 48% | 36% | 2.37:1 |
| Medium | Any | 65% | 55% | 2.10:1 |
| Large | Any | 82% | 78% | 1.87:1 |
| By Position | Top / Bottom | 82% | 35% | 4.17:1 |
| By Position | Left / Right | 42% | 78% | 0.96:1 |
| By Position | Center | 75% | 70% | 1.90:1 |

The By Position rows apply only when **Card size** is By Position (stored as
`automatic`). Moving a Small, Medium, or Large card changes its position without
selecting those By Position dimensions. Editing dimensions switches to Custom.

Calculate the card ratio as:

`card width:height = canvas width:height * width percentage / height percentage`

For example, Top / Bottom with By Position is `(16 / 9) * (82 / 35)`, or about
4.17:1. The percentages describe the outer card box; package decoration and
renderer-owned text insets may reduce the usable interior.

### Fill entire edge and custom dimensions

Fill entire edge forces width to 100% for Top / Bottom, or height to 100% for
Left / Right. The other dimension retains its effective value. For By Position
on a 16:9 canvas:

| Position with Fill entire edge | Canvas width | Canvas height | Card width:height (approximate) |
| --- | --- | --- | --- |
| Top / Bottom | 100% | 35% | 5.08:1 |
| Left / Right | 42% | 100% | 0.75:1 |

Custom, Auto Height, and Auto Width can produce other ratios. Design and test
against the effective dimensions rather than treating a preset name as a
universal image shape.

### Presentation and framed Media

Bible/Hymn Presentation uses a **centered Large card**, independently of the
scene's Preview/OBS position and size. Its 82% by 78% card is about 1.87:1 on a
16:9 Presentation canvas, or 1.40:1 on a 4:3 Presentation canvas. Presentation
does not apply the scene's Top / Bottom / Left / Right Fill Edge geometry.

Framed Media uses a separate sizing rule: Width determines a **16:9 media
surface**, with Height derived from that width and the canvas ratio. The
Bible/Hymn preset table above does not describe framed Media dimensions.

### Choosing image artwork

Use the image's actual proportions and intended composition when choosing
artwork. Cover may crop decorative borders or edge details; Stretch preserves
all pixels but changes their proportions. Test card images at every intended
size, including their Presentation shape. HTML/CSS cards can adapt decoration
to renderer-owned geometry; fixed image artwork cannot adapt in the same way.

Enabled makes an image eligible for Random. Current Random selection also uses
the scene's keyword filter, but does not automatically match image ratios to
card geometry. For example, use separate keyword filters for wide Bible cards
and standard Hymn cards when those scenes need different image pools.

A descriptive filename may include the source image ratio, but CRS does not
interpret filenames as preset or aspect-ratio instructions. Renaming an image
alone does not change its fitting or Random eligibility.


### Generated library thumbnails

CRS renders Card package thumbnails with the built-in Still Waters theme and Quiet Gradient
background, `Background` lettering behind the card and sharp `Card` lettering in front, and 50% Blur, Frost (tint), and Ice
coverage. This representative appearance does not use or change the user's
saved scene settings or package visual defaults. The Details preview continues
using the Bible Scene theme and its existing appearance.

A package author may optionally specify `thumbnail_values` in the manifest:

```json
"thumbnail_values": { "blur": 50, "frost": 50, "ice_coverage": 50 }
```

Only the listed controls with a declared matching capability accept overrides.
Values are clamped to 0–100; invalid values fall back to 50. Other fields are
ignored, including layout, theme, and resource URLs. Package controls outside
this supported set retain their existing renderer behavior. These values affect
generated thumbnails only. A supplied preview image follows the existing image
selection policy.

The thumbnail cache version changes so older generated images rebuild once.

Background thumbnails use the same fixed built-in Still Waters theme, retain
their own design and package controls, and show no lettering. Both Card
thumbnail labels are localized.
Foreground Scripture text and verse numbers are hidden in Card thumbnails.
Details previews keep their existing reference lettering and scene theme.

## Confined script-free HTML/CSS Cards

Use `"render_mode": "html_css"` for new script-free decorative Cards. The package
still declares `stylesheet` and optionally `fragment`, with `package_type: card`.
Package CSS/markup runs in a separate immutable package origin. It is not injected
into the renderer holding Scripture, captions, media, or layout. This is the same
resource policy used by confined HTML/CSS Backgrounds: packaged CSS/raster images/
fonts only, no package scripts, navigation elements, frames, form actions or
connections to web resources, CRS APIs, or other workspace files.

Author against `#cardDecorationHost` inside the decoration document. Its parent
`#stage` carries `data-card-id`. The fragment's allowed elements are div, span,
section, p, img and br. A legacy `.content-window` or `.scripture-content` selector
cannot style host text from this document. Do not switch an old manifest to this
mode without adapting its decorative selectors. There is no legacy host-page
loader or compatibility mode.

CRS controls the Card size, position, clipping and text stacking. Decorations are
clipped inside the chosen Card; foreground text remains renderer-owned and above
all decoration. The isolated document cannot blur the CRS Background itself.
Declare `capabilities.blur: true` to use renderer-owned backdrop blur, controlled
by the existing Blur setting. Declare `capabilities.frost: true` for the existing
Frost control and use `--crs-card-frost` (0--1) in your tint. Ice coverage uses
`--crs-card-ice-coverage` (0--1) when declared. Theme colors include
`--crs-card-background`, `--crs-card-border`, their `-rgb` counterparts, and the
existing primary/secondary/accent/background/text palette. All supplied colors
and numeric controls are bounded; no text or media URLs are sent to the package.

Card CSS animations use the shared app-owned timeline at a fixed gentle rate;
Preview/OBS share the output channel, while Presentation and Settings have their
own channels. No Card motion-control UI is added. Authors should honor
`--crs-animation-play-state` and `prefers-reduced-motion`. Card and Background
leases are separate: switching/removing a Card cannot retire the active Background.

The bundled native Frosted Glass remains on its renderer-owned path; it is not
converted into an iframe. See [Double Border source](package_examples/double_border/) for an installable test
Card, and `docs/HTML_CSS_BACKGROUNDS.md` for the shared asset boundary. Runtime
appearance and adversarial behavior still require actual CEF/OBS validation.
