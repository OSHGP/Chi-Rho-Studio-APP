# Decorative HTML/CSS Backgrounds and Cards

Authors can build simple decorative layouts and CSS animations without writing JavaScript. Add `"render_mode": "html_css"` to a Background manifest. Keep the usual `stylesheet` and optional `fragment` declarations; omit `script`, `worker_script`, and `native_renderer`.

This is the required script-free decorative format for installed and Guest Backgrounds/Cards. The host-page package loader has been removed. Accepted visual and standalone boundary checks do not replace the remaining actual CEF adversarial tests.

## Authoring

Supported fragment elements: `div`, `span`, `section`, `p`, `img`, `br`. Elements must be balanced. Supported attributes: `id`, `class`, `style`, `title`, `aria-label`, `aria-hidden`; images also support `src` and `alt`. The importer reconstructs and escapes the fragment; it does not insert raw package markup. Scripts, event attributes, links, forms, document metadata, SVG markup, embedded pages, and navigation elements are rejected.

Raster images use relative package paths (PNG/JPEG/WebP/GIF). Put referenced images, CSS, and WOFF/WOFF2 fonts inside the package. Runtime SVG, arbitrary HTML pages, and JavaScript resources are not served. CSS resource URLs resolve relative to their CSS file. Fragment image paths resolve relative to the fragment file. Symlinks and outside paths are rejected.

The isolated document provides `#stage` and `#backgroundHost.crs-background`. CSS affects only this decorative document. It cannot style the host Scripture, Card, or Presentation layout. The host retains its Card layer, including Frosted Glass backdrop rendering.

Theme color variables available on `#stage`: `--crs-primary`, `--crs-secondary`, `--crs-accent`, `--crs-background`, `--crs-background-alt`, `--crs-text-primary`, and `--crs-text-secondary`. Each also has a `-rgb` variant. Use explicit fallback values before the initial appearance message arrives.

Use `animation-duration: var(--crs-motion-duration, 48s)` and `animation-play-state: var(--crs-animation-play-state, paused)` for Animate/Gentle Motion controls. Classes `motion-off`, `motion-reduced`, and `decoration-hidden` are applied to `#stage`. Additional normalized numeric variables are `--crs-background-intensity`, `--crs-background-rotation`, and `--crs-background-opening-size`. CSS must opt into these controls. Animated image files do not use CSS animation controls.

See [Soft Clouds source](package_examples/soft_clouds/) for a complete simple authoring example. CSS animations now use an app-owned logical clock. Preview and OBS share the output channel, including newly created layers. Presentation and each Settings preview use independent channels. The bridge fixes `--crs-motion-duration` at a nominal 48 seconds and applies Speed/Gentle Motion through the animation playback rate. Different authored animation durations, directions, and delays are preserved. Animate off holds the shared clock; hidden layers resume its current position. Authored animations must opt into `--crs-animation-play-state` for visibility/pause behavior. CSS transitions are not synchronized.

## Animation design notes

User checks passed Preview/OBS synchronization and continuity when queued items change while retaining the same animated background. Presentation has an independent animation clock and appearance.

An animation that eases to a stop, reverses, or returns to its initial position can look like it restarted even when its playhead remains continuous. Prefer a seamless loop or continuous drift when viewers should perceive uninterrupted motion. Use sharp, solid moving markers while testing synchronization; diffuse gradients make position differences difficult to judge. Avoid relying on a particular initial pose when a scene becomes visible: a reused background can resume its shared clock at another point in the animation.

## Runtime boundary

Each package runs on its own loopback origin. Only its CSS, raster images, fonts, and app-owned bootstrap script are served. Package files are snapshotted for a lease; changes cannot substitute new bytes inside that origin. Per-file runtime limit: 4 MiB; total CSS/raster/font snapshot limit: 16 MiB.

The bootstrap receives validated appearance fields, never Scripture, media paths, or host layout. Package JavaScript cannot be declared in this mode. Navigation prevention uses the reconstructed HTML vocabulary and absence of package code, not an assumption that iframe sandbox/CSP alone prevents self-navigation. The server provides no redirect routes. Resource CSP starts from default denial and permits only package CSS/images/fonts and the specific trusted bootstrap script.

Design references: [HTML iframe sandbox](https://html.spec.whatwg.org/multipage/iframe-embed-object.html) and [Content Security Policy Level 3](https://www.w3.org/TR/CSP3/). Browser enforcement still requires adversarial tests on supported outputs.

## Validation

```sh
python tests/test_component_html_contract.py
node tests/test_component_html_bootstrap.cjs
CRS_HTML_TEST=1 node tests/test_component_worker_renderer.cjs
python tests/test_component_worker_contract.py
node tests/test_component_worker_renderer.cjs
```

These cover rejected active/navigation markup, traversal/symlinks, immutable runtime assets, unrelated-route denials, policy headers, authenticated/bounded controls, layer reuse, late acquisition, cleanup, and the existing worker path. They do not substitute for real browser resource-denial or visual tests. Follow the Quiet Glow README for manual checks.


## Shared Card path

Script-free Cards can use the same `render_mode: html_css` resource boundary.
They render inside `#cardDecorationHost` in a separate Card-sized origin frame,
with their own lease and app-owned backdrop blur. See `CARD_PACKAGES.md` for Card
selectors, controls and clipping. Unsupported prototype packages are rejected;
they are not silently converted.


## Required format

HTML/CSS Background and Card packages must explicitly declare `render_mode: html_css`.
Unmarked CSS packages, `render_mode: legacy` and page `script` entries are rejected
on install and installed/Guest reads. JavaScript Backgrounds use `worker_script`.
The renderer ignores stale host CSS/fragment/script URLs in old saved states.
Rebuild old prototype packages rather than enabling a compatibility mode.
