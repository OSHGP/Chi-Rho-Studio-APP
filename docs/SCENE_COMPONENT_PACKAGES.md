# Chi Rho Studio scene component packages

## Presentation Card size and transparent glass

Settings → Appearance → Presentation → Card size offers Fullscreen and Large
Card. Existing settings use Large Card (82% width, 78% height). Fullscreen uses
the full Presentation canvas for Bible/Hymn cards, preserving inner text padding
and automatic font fitting. Both sizes keep the centered audience layout and
work independently of Follow Scene Style / Fixed card selection. Fullscreen
also overrides Media Scene framing on Presentation for Video, Image and HTML.
Large Card follows the Media Scene display setting. Preview/OBS retain their
Media Scene framing. Media aspect fitting and audio policy remain unchanged.

Preview/OBS Card dimensions remain independent. Continuous eligibility still
compares their resolved size against 90% of the selected Presentation Card
dimensions. Auto Width keeps its existing width exception, but must meet the
height threshold. Presentation itself retains full Continuous context.

Glass Blur softens only backgrounds rendered inside CRS. With a Transparent
background, it cannot blur the camera or another source composited underneath
by OBS. Frost adds tint without requiring access to that underlying source.

## Package locations

Chi Rho Studio keeps application-owned and user-owned packages separate:

```text
chi_rho_studio/component_packages/bundled/
├── backgrounds/
└── cards/

workspace/component_packages/installed/
├── backgrounds/
├── cards/
└── layouts/

docs/package_examples/
```

**Bundled** packages ship with the application and are replaced by application updates. **Installed** packages belong to the portable workspace and are preserved when the application is updated or moved. `docs/package_examples` contains teaching samples rather than production components. Workspaces created before 0.14.14 are migrated automatically from `workspace/templates`; existing destination files are never overwritten.

Chi Rho Studio keeps **layout behavior**, **background appearance**, **card appearance**, and **Church Themes** separate.

```text
Scene Style = renderer geometry + background package + card package
Church Theme = editable semantic colors and typography variables
```

Bible, hymn, and Media output each choose their own Scene Style. Packages remain reusable across all content types.

- Background package extension: `.chirho-background`
- Card package extension: `.chirho-card`
- Both are ordinary ZIP archives.
- `.zip` is also accepted while developing a package.

Installed packages live in the active portable workspace:

```text
workspace/component_packages/installed/backgrounds/<package-id>/
workspace/component_packages/installed/cards/<package-id>/
```

### Display-name ownership

Bundled Chi Rho Studio Backgrounds/Cards use stable manifest IDs with localized operator-facing names/descriptions. Imported package metadata is creator-owned: Chi Rho Studio displays the imported `name` and `description` exactly as supplied and does not translate them.

Packages may also provide an optional `keywords` array as creator-suggested
library tags. Operators can edit Keywords from Content Libraries → Backgrounds &
Cards; those edits are stored as workspace-local library metadata and do not
rewrite the installed or bundled package.

## Renderer-owned geometry

Packages do **not** position or size the output. Chi Rho Studio owns:

- card position: top, bottom, left, right, or center
- preset, custom, or automatic-height card geometry
- optional full-edge geometry for top, bottom, left, and right cards
- top, center, or bottom content anchoring
- left, center, or right text alignment
- text size and line spacing
- 16:9 output stage geometry for Preview, Presentation, and OBS
- Bible scrolling and verse navigation
- hymn section navigation
- parallel translations
- Media framing for video, image, and Custom HTML

A top or bottom OBS card may float or use **Fill entire edge**, which forces full width. A left or right card may float or fill the full height while leaving the remaining composition to OBS. Full-edge cards use square renderer-owned corners even when a rounded built-in card is selected. Presentation ignores those camera-oriented positions: Bible and hymn cards are centered, and Media uses its audience-focused full-frame policy. Presentation may independently follow the scene card/background packages or use fixed components without changing geometry.

Packages own appearance only:

- backgrounds paint or animate the stage background layer
- cards paint the panel, border, corners, shadow, and decoration

## Required files

```text
manifest.json
style.css
```

Optional files:

```text
fragment.html
preview.png
README.md
LICENSE.md
NOTICE.md
assets/
```

Place these package documents at the package root:

- `README.md` (or `README.txt`) describes the package and explains how to use it.
  Open it with **Package Help** in Card or Background Details.
- `LICENSE.md` states the package license and permissions.
- `NOTICE.md` carries applicable copyright and attribution information for the
  package and included assets. Put required attribution here even if the README
  also mentions it.

**Help → Licenses & Notices → Package documents** shows LICENSE and NOTICE as
plain text, one entry per original installed package. A README alone does not
establish permission to use its content. Each package author remains responsible
for the terms of included images, fonts, and other assets.

A package may contain one enclosing folder. Distribute the manifest and every
asset in one ZIP file; the installer expands that file into one installed
package directory. Native code and executable files are rejected. Keep every
declared file and asset reference inside that directory.

The installer checks ZIP paths, expanded size, allowed file types, and declared
manifest files. ZIP symlinks, backslash paths, and drive-style paths are rejected.
Declared files must resolve inside the package. Dependency checks inspect CSS,
HTML, SVG, and JavaScript for detected missing assets, outside files, web-hosted
resources, and external embeds. Put images, fonts, stylesheets, and scripts in
the package and use relative references, including relative CSS imports.

Backgrounds and Cards are decorative layers. Prefer subtle motion, such as a
shine along a card border or slowly moving clouds, and expose only the small
appearance controls supported by the manifest. CRS owns text and layout.

**Decorative packages use confined formats only.** Script-free Backgrounds and
Cards must declare `"render_mode": "html_css"`; JavaScript Backgrounds declare
`worker_script` and use the Canvas worker contract. `script` and legacy/unmarked
CSS packages are rejected on install and when read from installed or Guest
libraries. Native rendering is reserved for bundled CRS components. No package
CSS, HTML fragment or JavaScript is loaded into the host output page, including
URLs restored from old saved states. Rebuild unsupported prototype packages;
there is no compatibility mode. Package files are not deleted by this policy.

HTML/CSS package-local CSS, raster images and WOFF/WOFF2 fonts are served from
immutable snapshots on separate origins. Workers receive drawing controls only.
See [HTML_CSS_BACKGROUNDS.md](HTML_CSS_BACKGROUNDS.md) and the Canvas contract below
for the exact supported inputs. Media HTML and CRS HTML use separate policies.
The remaining actual CEF adversarial checks are still required; removing this
loader does not by itself certify every runtime boundary.

## Background manifest

```json
{
  "format_version": 1,
  "package_type": "background",
  "render_mode": "html_css",
  "id": "example.soft_clouds",
  "name": "Soft Clouds",
  "version": "1.0.0",
  "author": "Example Church",
  "description": "Slow theme-colored clouds.",
  "keywords": ["Clouds", "Calm", "Nature"],
  "stylesheet": "style.css",
  "fragment": "fragment.html",
  "preview": "preview.png",
  "theme_variables": [
    "--crs-background",
    "--crs-primary",
    "--crs-accent-rgb",
    "--crs-motion-speed",
    "--crs-motion-travel",
    "--crs-motion-travel-fraction",
    "--crs-motion-travel-distance"
  ],
  "capabilities": {
    "transparent": false,
    "animation": true,
    "static_mode": true,
    "reduced_motion": true,
    "intensity": true,
    "theme_colors": true,
    "automatic_dimming": true,
    "recommended_dimming": 22,
    "safe_region": "center-wide",
    "motion_modes": ["scroll"],
    "directions": [
      "left_to_right",
      "right_to_left",
      "up_to_down",
      "down_to_up"
    ],
    "angle": true,
    "speed": true,
    "travel": true
  }
}
```

## Card manifest

```json
{
  "format_version": 1,
  "package_type": "card",
  "render_mode": "html_css",
  "id": "example.double_border",
  "name": "Double Border",
  "version": "1.0.0",
  "author": "Example Church",
  "description": "A theme-colored double-line card.",
  "keywords": ["Frame", "Traditional"],
  "stylesheet": "style.css",
  "fragment": "fragment.html",
  "theme_variables": [
    "--crs-card-background-rgb",
    "--crs-card-border",
    "--crs-accent"
  ]
}
```

## Experimental worker backgrounds

Worker backgrounds receive an app-owned animation timeline in addition to the
appearance controls. Preview and OBS share its phase and rotation across verse
changes and OBS layer swaps. Hidden workers may stop drawing while the timeline
continues. Presentation and Settings use independent timelines. Animate off
freezes the timeline; changes to speed or rotation preserve its current position.
Packages must use these timeline samples to synchronize their own drawing.

The optional `worker_script` entry opts a **Background** into the experimental
canvas-worker renderer. It replaces the page `script`, `fragment`, and
`stylesheet` entries; combining them is rejected. Cards use confined HTML/CSS
or bundled native rendering. Page scripts are unsupported.

```json
{
  "format_version": 1,
  "package_type": "background",
  "id": "example.worker_clouds",
  "name": "Worker Clouds",
  "worker_script": "worker.js"
}
```

CRS creates a separate loopback origin per package/script version and host
origin. Only a trusted bootstrap page and the drawing script are served there;
CRS APIs, workspace paths, other packages, and filesystem routes are absent.
The worker response blocks network connections, script imports, evaluation,
and additional workers with CSP. The package cannot access the host DOM or
navigate a page. Browser-managed storage on its isolated origin remains
available; this is not an OS process or a guaranteed CPU/GPU limit.

The script receives `init` with a transferred OffscreenCanvas and `state`,
then `state` updates. Drawing inputs are `width`, `height`, `animate`, `gentle`,
`visible`, `speed` (1-100), `rotation`, `opening`, and `intensity` (0-1), plus
validated hex colors in `colors`: `primary`, `secondary`, `accent`, `background`,
`backgroundAlt`, `textPrimary`, and `textSecondary`. No Bible/Hymn text, Media
URLs, audio settings, or CRS control state is sent. After its first draw, the
script should send `{type: "ready"}`. Other worker messages cannot apply host
styles or invoke CRS controls. Stop drawing when `visible` or `animate` is false.

This first version supports one self-contained JS drawing file and generated
canvas images. It has no image/font/library asset broker, CSS/HTML fragment
support, or LAN-client support. Test with local Preview, Presentation, Settings,
and OBS. Existing Frosted Glass remains a host-applied Card and blurs the live
background. Media, Media Details listening, and output sound keep their existing
playback paths. Preview/OBS retain their common visual policy; Presentation
retains its independent appearance policy.

## Optional graphics-demand declaration

Background and Card authors may include this advisory manifest field:

```json
"performance": {
  "graphics_demand": "moderate"
}
```

Supported values are `low`, `moderate`, `high`, and `unknown`. Missing or
unrecognized values are treated as `unknown` and displayed as **Not specified**.
CRS Details displays the author-declared rating; installation shows a plain-text
notice for `high`. Unknown ratings do not interrupt installation. This metadata
is retained in the installed manifest and can support future catalog filtering.

These are author estimates, not CRS measurements or certified hardware
requirements. Consider CPU as well as GPU cost, output resolution, multiple
outputs, and effects such as card backdrop blur. Test on modest hardware before
declaring `low`. Reduce Effects/Gentle Motion and Animate off remain useful
where supported. Elaborate animation is allowed; the rating never relaxes
resource validation or grants access to CRS controls, files, or the network.

## Identifier rules

`id` must:

- contain 2–64 characters
- begin with a lowercase letter or number
- use only lowercase letters, numbers, periods, dashes, and underscores
- not duplicate a built-in component ID

Examples:

```text
anytown.clouds
church_gold_frame
lower-third-dark
```

Installing an existing custom package ID offers **Replace Existing**, **Keep Both**, or **Cancel**. Keeping both requires a new unique ID.

## Decorative renderer hooks

Inside the isolated HTML/CSS page, Backgrounds use `#stage` and
`#backgroundHost`; Cards use `#stage` and `#cardDecorationHost`. These nodes belong
to the decoration, not to the host output page. Scripture, lyrics, references,
translation labels, Media, Card geometry and layout are not exposed to packages.
Old `.content-window`, `.text-frame` and `.scripture-content` selectors cannot
style host content. Adapt old source examples before rebuilding their ZIPs.

## HTML/CSS drawing inputs

The trusted bridge supplies these color variables, with corresponding `-rgb`
forms for alpha colors:

```css
--crs-primary
--crs-secondary
--crs-accent
--crs-background
--crs-background-alt
--crs-text-primary
--crs-text-secondary
--crs-card-background
--crs-card-border
```

For example, a Card styles its isolated decoration:

```css
#cardDecorationHost {
  border: 3px solid var(--crs-card-border);
  background: rgba(var(--crs-card-background-rgb), .88);
}
```

The bridge supplies bounded Intensity, Rotation, Opening Size, Frost and Ice
Coverage values where supported. CSS animation uses `--crs-motion-duration`
(nominal 48 seconds) and `--crs-animation-play-state`. The shared playhead applies
Speed and Gentle Motion without resetting authored animation positions. Only
`.motion-off`, `.motion-reduced` and `.decoration-hidden` are exposed as motion
classes. Host Direction/Angle/Travel CSS classes and geometry variables are not
available inside the HTML/CSS decoration; advertise only implemented controls.
Canvas workers receive their separately bounded appearance inputs, including
Stars direction and flare controls. Packages never receive host text or state.

## Optional HTML fragment

`fragment.html` is inserted inside either `#backgroundHost` or `#cardDecorationHost`.

```html
<div class="cloud cloud-one"></div>
<div class="cloud cloud-two"></div>
```

Do not include `<html>`, `<head>`, or `<body>` tags.

## JavaScript and asset rules

Package page JavaScript is unsupported. For procedural Background animation,
use `worker_script` and the Canvas contract above. Script-free decorative HTML
must use the restricted vocabulary documented in the HTML/CSS guide. Keep all
assets inside the package; web resources, outside paths and missing assets are
rejected. The worker currently receives code and appearance inputs, without an
arbitrary package-asset API. HTML/CSS supports CSS, packaged raster images and
WOFF/WOFF2 fonts; active SVG and navigation markup are unsupported.

## Author validation checklist

1. Build one ZIP with a supported manifest and every declared asset. Use
   `render_mode: html_css` for script-free decorations or `worker_script` for a
   Canvas Background; omit `script`. Old archives need rebuilding before import.
2. Verify package-relative paths and offline rendering. Use the confined Card,
   Quiet Glow or worker Cloud Tunnel fixtures as current references.
3. Check Preview, Presentation and OBS, plus every advertised appearance control.
4. Check Animate pause/resume, Gentle Motion, switching packages and uninstalling.
5. Save and open a foreign `.chirho`; Guest Close must remove temporary resources.

## Transparency

A transparent background must declare transparent capability and must not paint an opaque full-stage element:

```json
"capabilities": {
  "transparent": true,
  "animation": false,
  "static_mode": true,
  "reduced_motion": false,
  "intensity": false,
  "theme_colors": true,
  "automatic_dimming": false,
  "recommended_dimming": 0,
  "safe_region": "full-frame-safe",
  "motion_modes": [],
  "directions": [],
  "angle": false,
  "speed": false
}
```

In OBS, place the Chi Rho Studio Browser Source above the camera source. The in-room Presentation uses its configured Presentation fallback/Theme behavior behind transparent output.

## Missing package fallback

Output remains usable when a custom package is missing or damaged:

```text
Missing background → Transparent
Missing card       → Plain Panel
Missing theme      → built-in fallback theme
```


## Background capability foundation

Format-version-1 background manifests may omit all newer capability fields. Chi
Rho Studio supplies conservative defaults so older packages remain compatible.

Supported safe-region values are:

```text
center
center-wide
upper-center
lower-detail
edge-detail
full-frame-safe
```

A safe region is metadata for predictable composition. It does not give a
background permission to move or resize the card.

`recommended_dimming` is an integer from 0 through 80. The renderer owns the
actual dimming layer. Automatic dimming and its black halo are suppressed when
an HTML card is selected, including built-in and installed cards: these cards
supply their own theme contrast. Card-authored shadows remain. Applicable
Appearance dimming controls are disabled for a selected HTML card, while the
saved preference is retained for image cards and the None card. Presentation
applies this rule to its effective card, including Follow Scene Style.

Dedicated author guides (still being refined) are available at:

```text
docs/BACKGROUND_PACKAGES.md
docs/CARD_PACKAGES.md
```


Bundled Stars uses an isolated Canvas worker; see
the bundled Background source. It receives the shared
playhead and bounded appearance controls rather than host DOM events.

Backgrounds may declare `capabilities.flare_intensity` to expose a separate
Flare Intensity slider in Library Details. The optional creator default is
`visual_defaults.flare_intensity` (0 through 100; default 60). CRS delivers
`--crs-background-flare-intensity` (0 through 1) to the component. Zero removes
flare rays while retaining points. This control remains usable in static mode
and is stored with the Background behavior in queued scene snapshots.

Cards can opt into `capabilities.blur` and `capabilities.frost` with optional
`visual_defaults.blur` / `visual_defaults.frost` values (0 through 100). Library
Details stores operator overrides separately from the package. The renderer
provides `--crs-card-blur` (0 through 36px) and `--crs-card-frost` (0 through 1).
Use backdrop blur for background detail; do not apply a filter to foreground
content. See CARD_PACKAGES.md for preview behavior and fallback expectations.

### Optional Card Ice Coverage

`capabilities.ice_coverage` exposes a 0--100 Details slider, with an optional
`visual_defaults.ice_coverage` creator default (50 if omitted). The renderer
publishes `--crs-card-ice-coverage` as 0--1, preserving zero. It is independent
of `--crs-card-blur` and `--crs-card-frost`; only packages declaring the capability
show the control. A Card implements its own ice texture and reveal mask.
Coverage zero should remove the ice decoration without disabling Blur or Frost.

### Optional Background Rotation and Opening Size

`capabilities.rotation` and `capabilities.opening_size` expose separate 0--100
Details sliders. Creator defaults use the matching `visual_defaults` keys.
The renderer provides `--crs-background-rotation` and
`--crs-background-opening-size` as 0--1. Opening Size remains enabled in static
mode. Rotation is motion-only and independent of Speed. Backgrounds without
these capabilities do not show the sliders. Values persist with scene styles,
fixed Presentation appearance, and portable component metadata.


## Visual Defaults reference

Only declare optional controls that the component actually implements. CRS
normalizes and stores their creator/operator values and supplies these renderer
variables; the package owns the effect's geometry and artwork.

| Component | Capability and `visual_defaults` key | Slider / omitted default | Renderer CSS variable | Static use |
| --- | --- | --- | --- | --- |
| Background | `flare_intensity` | 0--100 / 60 | `--crs-background-flare-intensity`, 0--1 | Enabled |
| Background | `rotation` | 0--100 / 0 | `--crs-background-rotation`, 0--1 | Disabled |
| Background | `opening_size` | 0--100 / 60 | `--crs-background-opening-size`, 0--1 | Enabled |
| Card | `blur` | 0--100 / 50 | `--crs-card-blur`, 0--36px | Enabled |
| Card | `frost` | 0--100 / 20 | `--crs-card-frost`, 0--1 | Enabled |
| Card | `ice_coverage` | 0--100 / 50 | `--crs-card-ice-coverage`, 0--1 | Enabled |

For example, a glass Card can include these manifest fields:

```json
{
  "capabilities": {"blur": true, "frost": true},
  "visual_defaults": {"blur": 50, "frost": 20}
}
```

This is a manifest excerpt, not a complete installable manifest. Package-local
creator defaults remain unchanged when the operator saves workspace overrides.
Preserve zero when reading values: zero is an intentional setting, not a request
for the omitted default. Canvas workers should redraw on appearance-state
messages, including when animation is disabled.

Extend the author validation checklist to test each advertised control at zero,
its creator default, and its maximum. Check Animate off, hidden-view pause,
repeated state updates, and switching away/back. Cancel outstanding frames and
timers and release listeners, observers, canvases, and cached resources on the
drawing view's removal. Do not let state updates start competing loops.

For Cards, preserve readable foreground text and renderer-owned geometry while
changing Blur, Frost Amount, and any Ice Coverage independently. Test dark and
light Themes, edge fill, small/large Cards, and the intended 16:9 output resolutions.
A successful installer/runtime test is not a substitute for actual CEF playback
and resource-use checks.

### Read-only animation capability

**Animated** in Background/Card Details is a read-only indicator of the
package's declared animation capability. It tells operators that animation
controls are supported. Users cannot reclassify packages through the app.

The Animated/Static icon, Type sorting, Animated Only filter, and selector
grouping use that capability. **Animate** controls playback independently;
turning animation off does not change the package's Animated classification.
Images remain Static. There is no separate editable classification flag.

### Image fitting in Appearance

For Bible/Hymn Card preset dimensions, resulting aspect ratios, Fill Edge,
Presentation, and image-artwork considerations, see
[Card preset aspect ratios](CARD_PACKAGES.md#card-preset-aspect-ratios).

Background and Card image selections in Bible/Hymn Scene Appearance have
independent **Image fit** choices. Media Scene Appearance also supports fitting
its Background image; its Media Area keeps its existing media fitting rules.
Fixed Presentation Background/Card image overrides have their own fit choices.
Follow Scene Style inherits the active scene's image fitting.

- **Cover** (default): preserve proportions, center the image, and crop excess.
- **Contain** (Background images only): show the whole image without distortion; unused area stays transparent.
- **Stretch**: fill the selected area by changing image proportions.

Card images offer Cover and Stretch. A stored Contain card choice is normalized
to Cover. Cover is the default until the user chooses a different supported fit.

Fit controls appear for image selections, including Random. Choices persist
independently and apply to Preview, OBS/browser output, Presentation, and queue
thumbnail rendering. HTML component package layouts remain creator-controlled.

### Scene card sizing and long-content previews

Scene Appearance presets populate the effective Width and Height. Both fields
remain editable unless Fill entire edge locks one at 100%. Editing a dimension
switches to Custom and preserves the other dimension. By Position uses the
existing position-based dimensions; its stored key remains `automatic`.

Auto Height (`auto_height`) is available for Bible and Hymn Scene cards. It is
an explicit calculation: select the mode, adjust Width, Text size, Line spacing
and the card, then click **Calculate from Text**. The button shows Calculating…
and is disabled while work is pending. After a result exists it says
**Re-Calculate**. Sizing-input or installed-content changes show an amber recalculation notice;
they retain the saved numeric height until another calculation is requested.
Selecting a preview example or advancing through verses never starts a scan.
Restoring defaults clears the saved calculation metadata. The persisted basis
uses installed Bible content identities and Hymn content-update metadata rather
than database-file timestamps. Ordinary session/settings writes, database
checkpoints and reopening Settings do not invalidate the saved calculation.
Auto Height is for single-verse Bible display. Parallel Bible output falls back
to Large when the saved mode is Auto Height; other explicitly selected manual
sizes remain available. Appearance recommends Large for parallel verses.

CRS ranks wrapped verses/sections across installed content using the renderer’s
1920-pixel logical canvas. Bible ranking runs
in short Qt event-loop batches, reuses identical verse layouts and cancels
superseded requests. New Testament-only content works without Esther. Chromium
measures the selected reference at the configured font size in the real text
viewport, including card insets, footer, the content’s bottom line of padding
and Bible label spacing, and reports the resulting percentage
and overflow through the isolated Settings token/current revision. Font loading
must finish before a percentage can be accepted. The editor ignores results for
obsolete inputs or preview revisions. No calculation changes the live slide;
saved settings use the existing deferred Refresh/next-take flow.

The saved height stays within 15--100%, with the existing 35% minimum for
Top/Bottom. Left/Right Fill entire edge switches Auto Height to Custom and locks
height at 100%; Top/Bottom fill keeps Auto Height and locks width at 100%. Text
fitting still reduces text when a section cannot fit the saved height. If the
calculation needs more than 100%, Appearance shows an amber overflow notice
below the preview as normal application text. Preview readiness is separate
from sizing feedback; live output does not show these notices.

Presentation retains its existing centered Large Bible/Hymn layout. Framed
Media retains width-only sizing and a derived 16:9 height.

The shared Appearance Text example selector offers a sample passage/hymn or a
long-content example. Esther 8:9 comes from the selected/default installed
Bible, retaining that translation's book name and direction; a missing verse
shows an unavailable message. The hymn example selects one real lyric section
from the first available preferred language, ranked by wrapped Qt text height
at the current scene width and font. This is a preview estimate; Chromium
performs the actual output layout. With no hymnal installed, the preview says
No hymnal available. Auto Width follows the same explicit calculation workflow. It preserves the
chosen height and calculates one saved width from installed single verses or
hymn sections. Width stays within 20--100%. Change height, font, spacing, theme
or installed content and use Re-Calculate; preview examples never resize it.
The renderer remeasures wrapping at each candidate width. If full width is not
enough, it saves 100% and shows an overflow notice recommending more height or
smaller text. Parallel Bible output uses Large for either calculated mode.
Top/Bottom Fill entire edge switches Auto Width to Custom with width locked at
100%; Left/Right fill keeps Auto Width with height locked at 100%. Each mode
retains its own saved result; Media and Presentation keep their existing sizing.

While Settings is open, changing installed Bible/Hymn content shows a wrapped
amber notice only when that scene uses Auto Height or Auto Width and its saved
content reference is stale (or no calculation has been saved yet). Manual sizes
and presets do not show this reminder. Each library checks its own scene. Review Appearance
opens the matching scene through normal Settings navigation and acknowledges
the notice. A later content change shows it again. Catalog refreshes without
installed-content changes do not trigger it. Reviewing never starts a scan or
changes saved dimensions; use Re-Calculate when needed. These reminders are
local to the current Settings session, including temporary Guest content.
Returning from Appearance clears an obsolete notice after a successful
calculation or switching to a manual size.


Calculation validity compares current inputs with the saved inputs. Returning
font, spacing or the fixed dimension to its calculated value clears the stale
notice without a scan. Moving an unfilled card does not invalidate its result;
Fill entire edge compares the effective filled axis. Top/Bottom temporarily
applies its minimum height, while calculated modes retain the underlying free
height so moving back restores it. Increasing a saved calculated height to that
minimum does not require a scan; changing Auto Width's fixed height does.

## Bulk image collections

Use an [image collection ZIP](IMAGE_COLLECTIONS.md) to distribute multiple still
Background/Card images with titles, stable IDs, creator/source metadata, and
keywords. Install it through Backgrounds & Cards > Install Packages. This format
is separate from HTML/CSS component packages and does not choose Card presets.
