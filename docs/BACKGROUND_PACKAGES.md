# Background package author guide

> **Work in progress for the Chi Rho Studio prototype.**
>
> This guide describes the implemented background package contract and current
> examples. The built-in visual set and author workflow remain subject to
> local and cross-platform output testing.

## Purpose

Backgrounds provide **atmosphere**. They may paint or animate the stage, but they
do not position Scripture, lyrics, cards, references, Media content, or
other renderer-owned content.

Church Themes provide colors and typography. Cards provide readability and
structure. Scene Styles and the standard renderer decide placement and geometry.

## Current capability foundation

Background packages may optionally declare support for:

- static mode
- animation and the `reduced_motion` capability (shown to operators as **Gentle Motion**)
- intensity control
- Church Theme colors
- automatic dimming behind text
- recommended dimming strength
- a predictable safe region
- motion mode, direction, angle, speed, and **Travel**
- **Flare Intensity**, **Rotation**, and **Opening Size**, when implemented

Advertise only controls the package implements. Decorative packages must use a
supported confined format; there is no host-page compatibility mode.

## Scene Style preview

Settings → Appearance provides a shared live 16:9 Scene Style preview above the
Appearance pages. It uses an isolated CEF standard-renderer session and loads
confined decorative views through separate package origins. Package CSS,
fragments and JavaScript never load into the host renderer.
Background selection, scene geometry, and applicable dimming changes can be
judged before Settings is saved without mutating live Preview, OBS, or
Presentation output. Background motion and intensity controls belong to Library
Details → Visual Defaults, rather than the Scene Appearance page.

CRS generates cached visual thumbnails for library lists and selectors. These
come from the renderer, not the optional package `preview.png` asset, which
remains reserved. Missing built-in thumbnails are generated during startup even
when an older cache already exists.

Library Details uses a live isolated preview for animation-capable Backgrounds,
including when Animate is turned off for tuning. Static-only Backgrounds use a
cached preview. If CEF preview services are unavailable, Details falls back to
the cached image. Unsaved live tuning does not change the running output.

Gentle Rain is the current native reference for deterministic generated detail:
individual drops are created consistently at page load, use theme variables,
and respond to the shared motion controls without requiring external assets.

### Travel

`travel` is the universal optional motion-distance capability. When a Background
declares `"travel": true`, Chi Rho Studio shows **Travel — Short to Long** as a
normalized 1–100 control. **Speed** answers *how fast* the effect moves;
**Travel** answers *how far across the scene* it moves before its motion repeats
or resets. The two controls should remain independent: increasing Travel should
not make the effect move faster. If a longer path is used, scale its animation
duration accordingly so the Speed-selected visual velocity stays consistent.

Travel is scene-relative rather than effect-relative. The Short end represents
about one third of one scene traversal; the Long end represents one complete
scene traversal along the selected Direction/Angle. Chi Rho Studio exposes:

- `--crs-motion-travel` — the raw 1–100 operator value
- `--crs-motion-travel-fraction` — the shared scene fraction (about `0.35`–`1.0`)
- `--crs-motion-travel-distance` — the corresponding scene-relative distance in pixels

The distance accounts for the current 16:9 stage dimensions and the selected
motion angle. Packages may add invisible entry/exit padding internally, but the
visible Travel component should keep this shared scene-relative meaning.

Packages should interpret Travel consistently even when the visual effect is not
rain (for example drifting particles, scrolling textures, clouds, light streaks,
or other moving layers). A package that does not meaningfully support motion
distance should omit the capability rather than showing an inactive or misleading
slider.

Travel and transformed-layer coverage must be designed together. A package that
exposes Travel must support the **full Long value** without revealing an edge or
seam at every declared Direction/Angle and supported aspect ratio. Use overscan,
tiling, wrapping, repeated fields, or element recycling as appropriate. Travel
remains a general authoring contract; Gentle Rain DLC does not expose Travel.

### Transform overscan

Background authors who rotate, translate, scale, or otherwise transform a visual
layer must give that layer enough **overscan** that its edges never enter the
visible stage. Test the full range of controls declared by the package, not only
the default values. In particular, a rotated rectangular layer may need much
more vertical overscan than expected on a 16:9 canvas.

Chi Rho Studio uses 16:9 output and exposes background angle values from 0°
through 45° when the `angle` capability is enabled. Package authors should test
at the minimum, default, and maximum supported angles and actual output sizes. Overscan should remain
outside the visible stage throughout animation as well; do not rely on the stage background to hide an
undersized transformed layer.

Gentle Rain DLC computes its rotated field bounds inside its isolated Canvas worker.

## Current shared contract

Until this guide is completed, use:

- [`SCENE_COMPONENT_PACKAGES.md`](SCENE_COMPONENT_PACKAGES.md) for manifests,
  installation, security restrictions, assets, CSS variables, and renderer hooks
- [Soft Clouds source](package_examples/soft_clouds/) for a confined HTML/CSS example
- [the bundled Stars worker](../chi_rho_studio/component_packages/bundled/backgrounds/stars/) for a Canvas example

Distribute a Background as one `.chirho-background` ZIP. Script-free packages
require `render_mode: html_css`; procedural Canvas packages use `worker_script`.
Rebuild old unmarked CSS/page-script archives before installing. Native rendering
is reserved for bundled components. Keep every asset package-local.

The current built-in references are **Transparent**, **Single Color**, **Quiet Gradient**, and **Stars**. Built-in display names/descriptions are localized by Chi Rho Studio while their manifest IDs remain stable. Imported package names/descriptions remain exactly as supplied by the package creator.

Background manifests may include optional creator-suggested `keywords` for
library filtering. Operators can edit Keywords locally from Details without
modifying the package itself; this also allows protected built-in Backgrounds to
be tagged for seasonal or message-specific use.

The final guide will add complete author examples after the built-in visual set and package-author workflow are settled.


## Stars: a bundled Canvas worker example

`chi_rho_studio/component_packages/bundled/backgrounds/stars/` contains
`manifest.json` and `worker.js`. Its worker paints a transferred OffscreenCanvas
and receives bounded drawing inputs and a shared animation playhead. It has no
host DOM, text, layout or output-control access.

Animate off holds positions. Gentle Motion slows movement and reduces star
density and brightness. Speed, four Directions, Intensity and Flare Intensity
remain supported, including zero intensity/flare values. A fixed seed and cached
sprites keep drawing repeatable; rendering runs at about 30 frames per second.


To adapt Stars, copy both files, change the manifest ID and creator metadata,
ZIP them, and test as an installed Background. Bundled IDs cannot be replaced.

### Optional Flare Intensity capability

Declare `"flare_intensity": true` in a Background manifest's `capabilities` to
show the 0 through 100 slider in Library Details -> Visual Defaults. It remains
available when Animate is off. Packages without this capability do not show it.
The optional `visual_defaults.flare_intensity` sets the starting value (60 if
omitted); operator changes are stored in workspace metadata, not bundled files.

The Canvas bridge supplies `flareIntensity`, normalized to 0 through 1. Workers
should redraw a static field when drawing-state messages change this value and
cache any regenerated sprites.
A value of zero must remove the flare rays while keeping the star points. This
control is independent of overall Intensity, Gentle Motion, and text dimming.

New queue items capture the value along with the Background's other visual
defaults. Existing queued snapshots retain their saved appearance. Fixed
Presentation Backgrounds use their selected Background's defaults; Follow Scene
uses the scene's value. Preview, Presentation, and OBS share the same renderer.

## Optional rotation and center opening controls

A Background may opt into `capabilities.rotation` and
`capabilities.opening_size`. Their optional creator defaults are
`visual_defaults.rotation` (0--100, default 0) and
`visual_defaults.opening_size` (0--100, default 60). Details exposes Rotation
and Opening Size independently of the existing Speed control. Rotation is
disabled with animation off; Opening Size remains usable on a still image.

CRS publishes normalized `--crs-background-rotation` and
`--crs-background-opening-size` values from 0 through 1. Packages implement
their own mapping to angular velocity and opening geometry. Zero rotation
should stop rotation without changing forward movement. Do not expose the
capabilities unless the package implements them.

The Quiet Cloud Tunnel DLC example uses a clear center in the Theme background
color, fixed pale translucent clouds, no center glow, slow forward movement,
and optional independent swirl. Its opening diameter is a percentage of the
shorter stage dimension. It caches eight small sprites and draws twelve bands
at about 20 fps; the raster is capped at 1280 by 960. Static mode paints a
complete arrangement and stops scheduling frames. Hidden views pause, and
removal of the confined view terminates its worker and releases its canvas and
sprite references. Test the actual CEF output for appearance and resource use.


## Example status and restrained motion

Quiet Cloud Tunnel (`oshgp.cloud_tunnel`, prototype version 0.1.0) is a separate
DLC candidate. The retired built-in Quiet Clouds is no longer shipped. Its creator defaults
are Intensity 35, Speed 15, Rotation 0, and Opening Size 65. The generic Opening
Size default remains 60 when a package omits its own value. Cloud pigment stays
pale and translucent while the Theme supplies the surrounding/background color.
The prototype has passed local installer/runtime checks and a user appearance
check; final output and performance validation remain part of author testing.

Keep movement optional and subdued. It can help viewers see that a silent stream
is still playing, but a complete static arrangement is equally valid. Animate
off must stop animation work without removing the design. Aurora artwork is
parked because its motion may be distracting; it is not part of the current set.

## Image backgrounds

Imported Background images are separate from component package artwork.
Appearance offers **Cover** (default), **Contain**, and **Stretch** for Background
images, independently for each Scene and fixed Presentation override. Cover
preserves proportions and crops excess; Contain preserves the whole image with
transparent unused space; Stretch changes proportions to fill the stage. Follow
Scene Style inherits the Scene choice. This is an image setting, not a package
capability; HTML Backgrounds continue to control their own artwork.

### Optional worker slant and angle bounds

Installed drawing workers may opt into `capabilities.slant: true`. Details then
shows a translated Left/Right Slant selector, stored as `visual_defaults.motion_slant`
(`left` by default). This is independent of the existing motion direction.
A single declared direction is retained and saved, but its redundant selector
and label are hidden, as with a single motion mode.

`capabilities.angle: true` exposes the existing Angle control.
`capabilities.angle_max` optionally limits that control and saved defaults to an
integer from 0 to 45 degrees; omitted or malformed values use 45. The Gentle Rain
test package uses 35. Its `visual_defaults.motion_angle` remains nonnegative;
Slant supplies the side, including when Angle is zero.

The constrained worker bridge now passes drawing-only `angle` (0–45 degrees)
and `slant` (`left` or `right`) alongside speed, intensity and Theme colors.
Workers must honor their own narrower angle limit. Rain interprets Left as
falling toward the lower left and Right as falling toward the lower right;
zero is straight down. No new routes or host privileges are granted. This does
not add angle/slant CSS variables to the separate HTML/CSS bridge, or change
built-in animation directions.

Library Details owns reusable defaults. Explicit queue values carry slant and
angle together; Guest/foreign overrides remain separate from Host defaults.
Fixed Presentation uses its own Background defaults; Follow Scene retains the
Scene values. Singleton visibility does not remove the stored direction.

## Retired built-in Backgrounds

`gentle_rain` and `quiet_clouds` are no longer bundled. Their native renderer
layers have been removed. Missing saved selections use Transparent through the
existing Scene, Presentation and queue/preview fallback paths; this does not
select or install a DLC automatically. Cards and the existing None behavior are
unchanged. Earlier native implementations remain in repository history.

Gentle Rain DLC keeps its separate stable ID `oshgp.gentle_rain_test`; its current
display name is Gentle Rain. Installed copies and their controls are unaffected.
Publish and maintain Background DLC packages through Admin. Quiet Cloud Tunnel
is the optional cloud package; Single Color remains bundled, with its separate
DLC/copy workflow still on TODO.

## Preview / OBS animation timing

The operator Preview represents CRS output sent to OBS, before OBS-only filters,
other sources and transitions. Matching controls alone are not animation sync.
Independent renderers can deliver nearby frames at different times; this is not
a pixel-identical frame-transfer system.

- Quiet Gradient uses a CRS-owned phase/rate shared by live Preview and OBS.
- Stars uses the shared drawing timeline and a fixed seed for repeatable stars.
- Canvas workers receive `state.timeline`: `phase`, `spin`, `phase_rate`,
  `spin_rate`, `css_time_ms`, `css_rate`, and `timestamp_ms`. Workers must sample
  these inputs rather than accumulating only locally delivered frame deltas.
  Use fixed or consistently supplied seeds for repeatable particle placement.
  Receiving the timeline does not prove a package uses it correctly.
- The trusted HTML/CSS bridge aligns authored CSS animations with the shared
  timeline. This does not synchronize animated image files or arbitrary Media
  HTML scripts. Color/layout transitions are intentionally separate.
- Presentation has independent decoration timing/appearance. Settings/Details
  previews are isolated; changing their controls must not drive live output.

During Admin package review, compare late joining/refresh, different frame
cadences, hide/show, Idle/back, resize, Theme changes, Animate and Gentle Motion,
and speed changes in Preview/OBS. Repeatability must be checked per package;
existing visual acceptance does not establish timing synchronization. Test the
actual CEF/OBS environment as well as deterministic automated simulations.
