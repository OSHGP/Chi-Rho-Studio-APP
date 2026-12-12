# CRS-Aware HTML Package Authoring

This document describes the **currently implemented and validated** CRS-aware
HTML package contract in Chi Rho Studio `0.15.1jp`.

The contract is intentionally small. HTML packages may declare the CRS values
they consume and a safe set of operator controls. Chi Rho Studio validates the
manifest, builds the native Media Details editor, supplies live scene state,
and can explicitly Bake the editable scene into an independent ordinary HTML
artifact.

This guide documents only behavior that is currently implemented and validated.
Nested repeatables remain outside the stable contract. New manifest concepts
are added only when real packages demonstrate the need and the implementation,
tests, manual validation, and documentation agree on one contract.

## 1. Authoring model

The lifecycle is:

```text
CRS-aware source package
        |
        v
Media Details
  - native CRS controls
  - live Draft preview
        |
        v
Bake Scene / Re-Bake Scene
        |
        v
standalone ordinary HTML artifact
```

The editable source and the published Bake are deliberately separate.

- **Draft** uses the editable package plus the current Media Details values.
- **Bake Scene** freezes the current scene controls and declared CRS values.
- **Baked view** shows the actual last published artifact.
- Later Draft edits do not alter the existing Bake.
- If Draft inputs no longer match the last Bake, CRS reports
  **Needs Re-Bake**.
- Guest and Open as Local consume the baked ordinary HTML artifact rather than
  installing an editable foreign CRS-aware source scene.

An HTML package declares data needs and controls. It does **not** create
arbitrary Qt / PySide widgets or execute arbitrary CRS-side code.

### Keep Presentation in Mind

When authoring a CRS-aware HTML package, remember that the final result is
**presentation content**, not simply a web interface.

Design for the intended output—typically a 16:9 display viewed from a distance
or delivered through a stream. Consider readable text sizes, sensible spacing,
safe margins, contrast, visual hierarchy, motion, and how much information is
visible at one time.

Avoid designing the final output like a dense settings page, dashboard, or
ordinary website simply because the content is implemented with HTML.

CRS provides the authoring controls and supplies their values, but the HTML
package remains responsible for presenting those values clearly and
intentionally on the final output.

## 2. Package structure

Custom HTML is installed as a ZIP package, with or without a CRS scene manifest.

Canonical structure:

```text
My Scene.zip
├── index.html
├── crs-scene.json
├── README.md
├── LICENSE.md
├── NOTICE.md
└── assets/
    ├── scene.css
    ├── scene.js
    └── ...
```

A single wrapper directory is also accepted:

```text
My Scene.zip
└── My Scene/
    ├── index.html
    ├── crs-scene.json
    └── assets/
```

The package must contain a root-level HTML entry point after the optional
wrapper directory is removed.

Place these package documents at the package root:

- `README.md` (or `README.txt`) describes the package and explains how to use it.
  Open it with **Package Help** in Media Details.
- `LICENSE.md` states the package license and permissions.
- `NOTICE.md` carries applicable copyright and attribution information for the
  package and included assets. Put required attribution here even if the README
  also mentions it.

**Help → Licenses & Notices → Package documents** shows LICENSE and NOTICE as
plain text, once for each original installed package. Baked views and Service
Plan copies are not separate rights entries. A README alone does not establish
permission to use the package.

Preferred entry names are:

```text
index.html
index.htm
```

If neither name exists, exactly one root-level `.html` / `.htm` file may serve
as the entry point.

Include package-owned CSS, JavaScript, images, and other assets in the
ZIP, then refer to them with relative paths. A ZIP containing only an HTML
entry file remains ordinary HTML; it does not require a CRS scene manifest.
If you use `<base href>`, keep it relative and include the resources resolved
from that base inside the ZIP.

New imports and relinks reject detected outside-package local paths, missing
package-local resources, and web-hosted file resources, including resources
resolved through `<base href>`. During local Custom HTML playback, the CEF helper
blocks requests outside the installed package, including dynamically constructed
web requests. External iframes are currently blocked during playback; an online
video embed exception remains future work.

### Package Filename Language Hint

If a package is intended for a specific language, developers are encouraged to
include a recognizable language tag in the distributed ZIP filename.

Examples:

    Announcements-en-US.zip
    Announcements-es-ES.zip
    Prayer-List-ru-RU.zip
    Offering-pt-BR.zip

This does not affect CRS behavior and CRS does not parse the filename as
package-language metadata. It is a distribution convention that helps churches
and operators identify the intended package language before installation.

If one package implements its own multilingual behavior, a language-neutral
filename may be more appropriate.

## 3. Manifest envelope

The manifest filename is always:

```text
crs-scene.json
```

Current envelope:

```json
{
  "schema": "chi-rho-studio.scene",
  "version": 1,
  "package_version": "1.0.0",
  "uses": [],
  "controls": []
}
```

Required values:

```text
schema  = chi-rho-studio.scene
version = 1
```

`uses` and `controls` are arrays.

`package_version` is optional release metadata for the downloadable package.
When present, it must be a non-empty string of at most 64 characters. CRS
shows it in Media Details and carries it into Baked HTML and Service Plans.
It is separate from the required numeric `version`, which describes the CRS
scene manifest format. Older packages without `package_version` show no
version row; CRS does not guess a version from the ZIP filename.

Ordinary Custom HTML without `crs-scene.json` remains ordinary HTML and does
not receive the CRS-aware Details authoring behavior.

## 4. Declaring CRS values with `uses`

`uses` declares passive workspace-owned values that the HTML scene wants CRS to
resolve.

Example:

```json
{
  "schema": "chi-rho-studio.scene",
  "version": 1,
  "uses": [
    "church.name",
    "church.logo",
    "theme.accent",
    "theme.text_primary"
  ],
  "controls": []
}
```

Declaring a use does not create a Media Details field. The value remains owned
by the Host workspace.

### Church Identity uses

Currently supported:

```text
church.name
church.logo
church.address
church.phone
church.bible_verse
church.saying
```

These resolve from the Host workspace's Church Identity data.

`church.logo` has additional Bake requirements because the final Bake must be
portable. Before Bake, the logo must resolve to a supported local workspace
image or supported self-contained image data URL. Required logo bytes are
copied into the baked artifact.

### Theme uses

Currently supported:

```text
theme.primary
theme.secondary
theme.accent
theme.accent_secondary
theme.background
theme.background_alt
theme.card_background
theme.card_border
theme.text_primary
theme.text_secondary
theme.text_dark
theme.shadow
theme.font_family
theme.display_font_family
```

A scene receives only the Theme values it explicitly declares.

`theme.accent_secondary` supplies a second accent color. Announcements uses
Accent for the highlighted event row and title divider, and Accent Secondary
for date badges. Themes without an explicit secondary accent fall back to
Accent. Bake captures both colors for Guest playback.

Built-in CRS themes are protected palettes. Select **Make a Copy** in Church
Themes to customize one; user copies can be edited and deleted. **High Contrast
Dark** and **High Contrast Light** provide plain, contrasting palettes. Background
images, card opacity, and scene styling can still affect the final contrast.

### Theme text and surface contrast

Theme colors are semantic inputs, not a guarantee that every combination is
readable. In particular, a Theme may have a dark Background and a light Card
surface with dark Primary text. Text designed for that Card cannot be assumed
to work directly on the Background.

Pair each text color with the surface actually behind it. Check headings,
ordinary rows, secondary messages, date badges and highlighted rows separately.
Keep the supplied text color when readable; if the package supports automatic
fallback, compare it with the selected surface and choose a readable fallback.
Announcements 1.0.7 uses a 4.5:1 threshold for opaque Theme text/background
pairs and otherwise chooses whichever of black or white has higher contrast.
This is package behavior, not automatic CRS recoloring or a new manifest field.

Test all stock Themes, including Wheat Harvest and Olive Harvest, and custom
light/dark combinations. Repeat with global and per-slide Theme selection,
Draft and explicit Bake. Images, translucency, gradients and shadows require
visual review of the composed output; a solid-color calculation alone does not
establish readability. Do not require all accents, borders and shadows to have
the same brightness.

This is important:

> Declaring no `theme.*` uses means the HTML scene's internal colors and fonts
> remain HTML-owned.

The Prayer List 3A test package used during development intentionally declares
no Theme uses, so its dark internal design does not change when the CRS Theme
changes.

Unknown `uses` may be preserved by the manifest for forward compatibility, but
an unsupported required use cannot be resolved into the current scene state /
Bake contract.

## 5. Native Media Details controls

Current stable control types:

```text
text
multiline
markdown
image
checkbox
choice
slider
spinbox
theme
group
repeatable
```

CRS owns the native PySide editor widgets and validation.

### Recommended control organization

Use the Announcements example as the common editor pattern for downloadable HTML
packages. Place **Global Settings** first, then the operator-authored content.
This makes Theme, layout, motion, and music easy to find before editing the
slides, prayer groups, or giving methods.

| Area | Typical controls |
| --- | --- |
| **Global Settings** | Theme, page style, logo options, transitions, durations, Loop, motion speed, and optional Music. |
| **Authored content** | Package-specific fields and repeatable items such as Slides, Prayer Groups, Giving Message, Giving Methods, and Footer. |

Use clear package-specific labels for content. A package may have several
content sections; omit sections it does not need. This organization is an
authoring convention, not a new manifest feature or required CRS schema.

When reorganizing an existing package, preserve control IDs and value types so
saved Media Details continue to map to the same values. Check any
`visible_when` sibling conditions and repeatable limits after moving controls,
then test Draft Preview and Re-Bake. A `group` changes editor layout; it does
not nest or rename values in scene state.

### Language and Localization

**CRS translates what CRS owns. The package translates what the package owns.**

CRS-owned interface elements follow the current CRS application language.
Examples include:

- standard Choose / Clear image actions;
- Add / Remove repeatable-row actions;
- Move Up / Move Down and drag-reorder actions;
- standardized Markdown help;
- validation and error messages;
- Draft / Baked preview controls;
- Restart and Enlarge;
- Bake / Re-Bake actions;
- Save / Close and other native CRS actions.

Package-authored strings remain package-owned and are not automatically
translated by CRS. Examples include:

- manifest `label` values;
- manifest `item_label` values;
- `choice` option text;
- package-provided default text;
- package and distribution names;
- text and headings rendered by the HTML itself.

For example, if a package declares a checkbox labeled `Enabled`, that word
remains in the language chosen by the package developer. The checkbox widget
itself and CRS-owned actions surrounding it remain native CRS UI and follow
the current CRS language.

Likewise, choice labels and option strings such as `Type`, `Plain Text`,
`Markdown`, and `Image` are package-owned strings. CRS does not rewrite those
values when the application language changes.

Package files and HTML should use UTF-8 and should not assume that
operator-entered content is English, Latin-only, or similar in length to the
package's own labels. Layouts should leave reasonable space for multilingual
content.

The current scene-state contract does not provide the selected CRS application
language or locale to the HTML package. A package that implements its own
multilingual presentation remains responsible for that behavior.

### Control IDs

State-bearing control IDs:

- must be non-empty;
- must start with a letter;
- may contain letters, numbers, `.`, `_`, and `-`;
- are limited to the current manifest ID length contract;
- must be unique in the scene value scope.

Keep IDs stable after a package is published.

Good examples:

```text
title
message
loop
speed
display_mode
animation.speed
```

### Authoring Defaults

Text-like controls should generally begin empty when their content is expected
to be authored by the operator.

For `text`, `multiline`, and `markdown`, omitting `default` already resolves to
an empty string. Declaring `"default": ""` is also valid.

Use a non-empty text default only when that text is genuinely part of the
package's intended initial behavior. Avoid filling a newly installed package
with example church names, announcements, prayer requests, service times, or
other content that an operator must erase before using the package.

Behavior controls such as checkboxes, choices, sliders, spinboxes, and Themes
should still declare sensible defaults when doing so improves the package's
initial behavior.

Documentation examples therefore prefer blank operator-authored text unless a
non-empty value is necessary to demonstrate a specific contract feature.

### Conditional Visibility with `visible_when`

A control may use `visible_when` to make its native Media Details editor
visible only when a direct sibling control has a particular value.

For example, a choice-controlled field:

```json
{
  "id": "markdown",
  "type": "markdown",
  "label": "Markdown",
  "visible_when": {
    "control": "type",
    "equals": "Markdown"
  }
}
```

Or a checkbox-controlled field:

```json
{
  "id": "duration",
  "type": "spinbox",
  "label": "Duration",
  "visible_when": {
    "control": "override_duration",
    "equals": true
  }
}
```

`equals` makes the control visible when the controller value matches the
declared value. `not_equals` makes it visible when the controller value differs.

`visible_when` currently follows these rules:

- the controller must be a direct sibling in the same `controls` array;
- the controller may be a `choice` or `checkbox`;
- exactly one of `equals` or `not_equals` must be declared;
- a `choice` comparison must match one of its declared options;
- a `checkbox` comparison must use JSON `true` or `false`;
- top-level controls and controls inside `repeatable` rows are supported;
- repeatable-row conditions are evaluated within that individual row.

Changing the controller updates the native Media Details editor immediately.

Conditional visibility does not remove or clear scene data. A hidden control
retains its current value, and that value continues through Save, Draft
Preview, scene state, and Bake. Package authors should therefore treat
`visible_when` as an authoring-interface presentation rule rather than a way
to omit data from the scene.

`visible_when` does not provide cross-group or cross-scope references. It also
does not provide AND / OR composition or an arbitrary expression language.

### `text`

Single-line string value.

```json
{
  "id": "title",
  "type": "text",
  "label": "Title",
  "default": ""
}
```

If no default is declared, the effective default is an empty string.

### `multiline`

Multiline **plain-text** string value.

```json
{
  "id": "notes",
  "type": "multiline",
  "label": "Notes",
  "default": ""
}
```

`multiline` remains a normal string in scene state. Newlines are preserved.

Use `multiline` when the package wants literal multiline text and does not want
CRS to describe the field to the operator as Markdown.

### `markdown`

Multiline Markdown string value with CRS-owned operator help.

```json
{
  "id": "message",
  "type": "markdown",
  "label": "Message",
  "default": ""
}
```

When a package declares `type: "markdown"`, CRS:

- builds the native multiline editor;
- places the standard CRS click-to-show info button beside the field label;
- supplies standardized, localized Markdown help;
- stores and sends the operator's **raw Markdown string** unchanged.

The info button is the same CRS control used elsewhere in the application. An
HTML package does not define the icon, tooltip behavior, help text, or native
editor widget.

CRS currently documents this minimum Markdown subset to the operator:

```markdown
# Heading
## Subheading
### Smaller heading

- Bullet item
* Bullet item

1. Numbered item

**Bold**
*Italic*
***Bold Italic***

Escape formatting:

\# literal #
\* literal *
\- literal -
1\. literal 1.
\\ literal \

Blank line = new paragraph
```

Backslash escaping is part of the CRS minimum Markdown contract for the
characters shown above. A package may support additional escapes or Markdown
syntax, but these documented forms should remain literal rather than being
interpreted as formatting.

The HTML package owns Markdown rendering and final presentation. CRS does not
convert the Markdown into HTML for the package.

A package may support additional Markdown syntax, but when it declares a
`markdown` control it should support at least the syntax CRS documents to the
operator. Do not declare `markdown` and then display its value only as literal
plain text.

The scene-state value remains an ordinary string:

```json
{
  "message": "## Community announcements\n\n- Sign up for the food drive."
}
```

This means the Markdown control does not require a scene-state protocol version
change and remains portable through Preview, persistence, and Bake as raw text.

### Church Identity-aware text controls

`text`, `multiline`, and `markdown` controls may explicitly allow Church
Identity references by declaring:

```json
{
  "id": "welcome",
  "type": "text",
  "label": "Welcome",
  "church_identity": true,
  "default": "Welcome to {CID.Name}"
}
```

Without `church_identity: true`, `{CID.*}` text remains literal and CRS does
not interpret it.

In a Church Identity-aware editor, typing `{` shows nonblocking token
suggestions. Continue typing a reference such as `{CID.Name}`, choose a
suggestion with Enter or a click, or type unrelated braces such as
`{weekends only}`. The editor does not replace text unless a suggestion is
chosen. Escape dismisses the suggestions.

CRS stores the operator's original token text. Draft Preview and Bake resolve
references from the current Host Church Identity without rewriting the stored
scene value.

Current scalar references:

```text
{CID.Name}
{CID.Logo}
{CID.Address}
{CID.Address.1}
{CID.Address.2}
{CID.Phone}
{CID.BibleVerse}
{CID.Saying}
```

`Address.N` uses one-based physical address lines. The requested line must
exist and contain a value.

Church Identity Saved Links use a stable public **Type + Name** reference.
Internal workspace link IDs are deliberately not part of the HTML contract.

Current public link types:

```text
Website
Giving
Social
Livestream
Contact
Registration
Other
```

Saved-link names are converted into readable token-safe names by replacing
runs of punctuation/whitespace with `-`. For example, `Online Giving`
becomes `Online-Giving`.

For a Giving link named `Online Giving`, the available forms are:

```text
{CID.LinkName.Giving.Online-Giving}
{CID.Link.Giving.Online-Giving}
{CID.QR.Giving.Online-Giving}
```

They resolve to the saved display name, saved URL, and a derived SVG QR data
URL respectively. The QR image is derived data; it is not stored in Church
Identity.

Public Type + Name matching is case-insensitive. If more than one Saved Link
has the same public Type + Name, that reference is ambiguous and CRS will not
silently select one.

Draft Preview is tolerant per control: a valid reference can still resolve
while a failing control keeps its original token text and reports the error to
the operator. Bake is strict; missing, malformed, unsupported, or ambiguous
references prevent a deterministic Bake.

Text, multiline, and Markdown controls inside `repeatable` rows may also
declare `"church_identity": true`. Each row resolves its own saved text in
Draft Preview and Bake. An invalid reference marks the affected row field in
Draft Preview and prevents Bake; the stored text retains its original token.

These controls may declare a string `"placeholder"` as an editor hint, for
example `"placeholder": "Give online at {CID.Link.Giving.Donation}"`.
The hint appears only when the field is empty. It is not a default, is not
stored as a value, and does not appear in Draft Preview or Bake. An operator
must enter text or insert a Church Identity reference to include it.

### `image`

An `image` control lets the operator select a workspace-owned image for the
scene:

```json
{
  "id": "hero_image",
  "type": "image",
  "label": "Hero Image"
}
```

Image controls do not accept a manifest `default`. A package-owned default
image belongs inside the HTML package itself. With no operator selection,
the scene-control value is the empty string.

When the operator chooses an image, CRS copies it into managed storage owned
by that installed Media item. The editable scene then receives a renderer-safe
URL shaped like:

```text
/user-assets/html-scene-assets/<media-id>/<asset-id>.png
```

An editable image-control value may not contain an arbitrary Host filesystem
path, a `file://` URL, a remote URL, an unrelated `/user-assets/` URL, or a
baked-artifact path.

Current supported operator-selected image formats are:

```text
PNG
JPEG
WebP
SVG
```

GIF is intentionally not part of the current image-control/Bake pipeline.

Managed image ownership is per installed Media item. A managed image URL from
one CRS-aware HTML scene cannot be assigned to another scene.

Each image selection receives its own managed asset identity. Re-selecting the
same source bytes does not overwrite the previous managed asset. Clearing or
replacing the control changes the scene value but does not immediately delete
the older file; workspace orphan/resource cleanup is a separate later audit.

Image controls are also supported inside `repeatable` rows.

During Bake, referenced managed scene images are copied into the standalone
artifact as content-addressed image assets. The baked control value is rewritten
to the portable artifact path, and the selected image bytes participate in Bake
staleness detection.

### `checkbox`

Boolean value.

```json
{
  "id": "loop",
  "type": "checkbox",
  "label": "Loop",
  "default": true
}
```

If no default is declared, the effective default is `false`.

### `choice`

One string chosen from a declared list.

```json
{
  "id": "display_mode",
  "type": "choice",
  "label": "Display Mode",
  "options": [
    "Continuous Scroll",
    "Pages"
  ],
  "default": "Continuous Scroll"
}
```

Requirements:

- `options` must be a non-empty array;
- option strings must be non-empty;
- duplicate options are rejected;
- an explicit default must match one declared option.

If no explicit default is supplied, CRS uses the first option.

The optional `presentation` field changes only the native CRS editor.

```json
{
  "id": "alignment",
  "type": "choice",
  "label": "Alignment",
  "presentation": "radio",
  "options": [
    "Left",
    "Center",
    "Right"
  ],
  "default": "Center"
}
```

Current presentations:

```text
dropdown   default
radio
```

The HTML scene receives the same ordinary option string regardless of
whether CRS presents the control as a dropdown or radio buttons.

Choice presentation is also supported inside `repeatable` rows.

### `slider`

A finite numeric value presented as a native horizontal slider with a
visible numeric value readout.

```json
{
  "id": "opacity",
  "type": "slider",
  "label": "Opacity",
  "min": 0,
  "max": 1,
  "step": 0.05,
  "default": 0.75
}
```

Requirements:

- `min` and `max` must be finite numbers;
- `max` must be greater than `min`;
- optional `step` must be greater than zero;
- optional `default` must be inside the range.

If no default is declared, the effective value begins at `min`.

The scene-state value remains an ordinary JSON number. Decimal ranges and
steps are supported.

### `spinbox`

`spinbox` uses the same numeric value/range contract as `slider`, but CRS
presents it as a native numeric spin box for direct exact entry or stepping.

```json
{
  "id": "duration",
  "type": "spinbox",
  "label": "Duration",
  "min": 1,
  "max": 60,
  "step": 1,
  "default": 5
}
```

Use `slider` when relative adjustment is useful. Use `spinbox` when the
operator benefits from entering or stepping an exact value.

Both controls deliver ordinary JSON numbers to the HTML scene and both are
supported inside `repeatable` rows.

### `theme`

`theme` is a CRS-owned native selector for package-owned HTML presets
and Host CRS Themes.

Example:

```json
{
  "id": "theme",
  "type": "theme",
  "label": "Theme",
  "themes": [
    {"id": "default", "label": "HTML Default"},
    {"id": "royal_blue", "label": "Royal Blue"},
    {"id": "parchment", "label": "Parchment"}
  ],
  "allow_crs_themes": true,
  "default": "html:default"
}
```

HTML preset IDs are declared without a namespace in `themes`, but the
scene-control value uses the `html:` namespace:

```text
html:default
html:royal_blue
html:parchment
```

When `allow_crs_themes` is true, CRS also exposes:

```text
crs:media
crs:<theme_id>
```

`crs:media` means the Theme currently assigned to the Media Scene.
A specific `crs:<theme_id>` selects that Host Theme for this scene only;
it does not change the active Theme or any Scene Appearance assignment.

A Theme control may provide HTML presets, CRS Themes, or both, but at
least one source must be available.

Rules:

- at most one `theme` control may exist in a scene, including in groups;
- HTML preset IDs use the normal stable control-ID syntax;
- labels are presentation text; IDs define preset identity;
- a manifest default may be a declared `html:<id>` value or `crs:media`;
- a package may not default to a Host-specific `crs:<theme_id>`;
- an operator may persist a specific `crs:<theme_id>`;
- if that Host Theme later disappears, the scene falls back to `crs:media`.

When an `html:*` preset is selected, the HTML package owns the final
visual presentation. CRS still resolves any declared `theme.*` passive
uses from the current Media Scene Theme so all declared uses remain
available and deterministic.

When `crs:media` is selected, declared `theme.*` uses resolve from the
current Media Scene Theme. When a specific `crs:<theme_id>` is selected,
they resolve from that Host Theme without changing global Appearance.

Bake freezes both the raw Theme control token and the resolved values for
every declared `theme.*` use.

### Per-row `theme_override`

A `repeatable` row can declare a `theme_override` child when individual items
need their own appearance. It uses the same `themes` and `allow_crs_themes`
properties as the scene-level `theme`, plus the `inherit` value. The row
selector starts at **Use Global Theme** and existing saved rows without this
field inherit the Global Theme.

```json
{
  "id": "slide_theme",
  "type": "theme_override",
  "label": "Slide Theme",
  "themes": [{"id": "default", "label": "HTML Default"}],
  "allow_crs_themes": true,
  "default": "inherit"
}
```

The row value is `inherit`, a declared `html:<id>`, `crs:media`, or a
specific `crs:<theme_id>`. `theme_override` is allowed only as a direct
`repeatable` child; it does not count toward the one scene-level `theme`
limit. A missing custom CRS Theme falls back to the Global Theme when Draft
Preview or Bake is refreshed. An existing Bake keeps its captured appearance
until Re-Bake.

CRS places row-aligned resolved palettes in the optional
`resolved_theme_overrides` scene-state and Bake field. The key joins the
repeatable and child IDs, such as `slides.slide_theme`; each array position
matches the saved row position, including disabled rows. `null` means the row
inherits or uses an HTML preset. For a selected CRS Theme, the row receives
only the declared `theme.*` uses. The HTML package applies the palette when
that row appears, and handles its own HTML presets. Bake records the selected
Theme token and the resolved palette so Guest playback does not depend on
Host Theme IDs.

### `group`

`group` is a **layout-only** container for related controls.

Example:

```json
{
  "type": "group",
  "label": "Animation",
  "controls": [
    {
      "id": "loop",
      "type": "checkbox",
      "label": "Loop",
      "default": true
    },
    {
      "id": "speed",
      "type": "slider",
      "label": "Speed",
      "min": 1,
      "max": 10,
      "step": 1,
      "default": 4
    }
  ]
}
```

A group:

- requires a non-empty `label`;
- requires a non-empty `controls` array;
- does not have its own state ID;
- does not create a nested JSON object;
- shares the surrounding control-ID namespace.

The example above produces:

```json
{
  "loop": true,
  "speed": 4
}
```

It does **not** produce:

```json
{
  "Animation": {
    "loop": true,
    "speed": 4
  }
}
```

Therefore this is invalid because the same value ID is declared twice even
though one declaration is visually inside a group:

```json
[
  {
    "id": "speed",
    "type": "text"
  },
  {
    "type": "group",
    "label": "Animation",
    "controls": [
      {
        "id": "speed",
        "type": "slider",
        "min": 1,
        "max": 10
      }
    ]
  }
]
```

### `repeatable`

`repeatable` creates an ordered array of structured row objects for content
such as announcement slides, prayer requests, giving tiles, or other repeated
scene elements.

```json
{
  "id": "slides",
  "type": "repeatable",
  "label": "Slides",
  "item_label": "Slide",
  "min_items": 1,
  "max_items": 10,
  "controls": [
    {
      "id": "heading",
      "type": "text",
      "label": "Heading",
      "default": ""
    },
    {
      "id": "body",
      "type": "multiline",
      "label": "Text",
      "default": ""
    },
    {
      "id": "image",
      "type": "image",
      "label": "Image"
    }
  ]
}
```

The resulting scene value is an ordinary ordered JSON array:

```json
{
  "slides": [
    {
      "heading": "",
      "body": "",
      "image": ""
    }
  ]
}
```

Array position is presentation order. Reordering rows therefore changes the
order delivered through Draft Preview, persistence, scene state, and Bake.

Current repeatable child-control types are:

```text
text
multiline
markdown
image
checkbox
choice
slider
spinbox
```

Repeatable rows currently do not support:

```text
group
repeatable
theme
```

`controls` must be a non-empty array. Child IDs must be unique within one
row scope, but a child may reuse an ID that exists outside the repeatable.

Bounds:

```text
default min_items = 0
default max_items = 25
maximum allowed max_items = 100
```

`min_items` must be zero or greater. `max_items` must be at least 1, may not
exceed 100, and may not be less than `min_items`.

An optional `max_items_by` rule can lower the active limit based on a choice
control elsewhere in the scene, including a layout-only group:

```json
"max_items": 4,
"max_items_by": {
  "control": "layout_style",
  "values": {"Tiles": 4, "Tables": 3}
}
```

The named control must be a choice and each key must match one of its options.
Counts must be within `min_items` and `max_items`. Switching to a style with a
lower limit preserves existing rows so the operator can remove extras. Draft
Preview reports the excess and Bake requires it to be corrected.

If no `default` array is declared, CRS creates the minimum required number
of rows and resolves each child using its normal default. With the default
`min_items` of 0, the initial array is empty.

If a `default` array is declared, its row count must fit the bounds and every
row value must satisfy the declared child-control contract. Image defaults in
repeatable rows must remain empty because operator-selected images belong to
the local workspace.

Repeatables may also opt into CRS-owned authoring helpers:

    "preview_focus": true
    "inherit_on_insert": ["type"]

`preview_focus: true` adds a CRS-owned **Show in Preview** action to each row.
Selecting a row temporarily pins Draft Preview to that row and highlights the
entire row card. The focused row may be previewed even when one of its own
controls marks it disabled for normal package playback. Selecting the focused
row again releases the pin.

Preview focus is transient authoring state. It is not part of the repeatable
array, is not returned as scene-control values, and is not persisted into Save,
Bake, or Service Plans. Packages that use this capability may inspect Draft
scene-state `authoring.repeatable_focus` to decide which row to render while
authoring.

`inherit_on_insert` is an array of direct repeatable child-control IDs. When the
operator clicks the `+` action on a row, CRS first creates the new row from its
normal declared defaults, then copies only the listed child values from the row
whose `+` action was used.

For example:

    "inherit_on_insert": ["type"]

lets a newly inserted announcement slide inherit only the source slide's
`type`. Its text, images, enabled state, duration override, and other fields
still use their normal defaults unless those IDs are also explicitly listed.
The empty-list **Add** action has no source row and therefore uses normal
defaults without inheritance.

`inherit_on_insert` entries must name existing direct children of that
repeatable. Duplicate or unknown IDs are rejected.

The native editor supports Add/Remove, Move Up/Move Down, and held-mouse drag
reordering. During a long drag, the upper portion of the visible editor scrolls
up, the center is neutral, and the lower portion scrolls down. Scrolling stops
at the content boundaries, and direction can reverse without releasing the
drag.

## 6. Representative current manifest example

```json
{
  "schema": "chi-rho-studio.scene",
  "version": 1,
  "uses": [
    "church.name",
    "theme.accent",
    "theme.text_primary"
  ],
  "controls": [
    {
      "id": "title",
      "type": "text",
      "label": "Title",
      "church_identity": true,
      "default": "Welcome to {CID.Name}"
    },
    {
      "id": "hero_image",
      "type": "image",
      "label": "Hero Image"
    },
    {
      "id": "alignment",
      "type": "choice",
      "label": "Alignment",
      "presentation": "radio",
      "options": [
        "Left",
        "Center",
        "Right"
      ],
      "default": "Center"
    },
    {
      "id": "theme",
      "type": "theme",
      "label": "Theme",
      "themes": [
        {
          "id": "default",
          "label": "HTML Default"
        }
      ],
      "allow_crs_themes": true,
      "default": "html:default"
    },
    {
      "type": "group",
      "label": "Animation",
      "controls": [
        {
          "id": "loop",
          "type": "checkbox",
          "label": "Loop",
          "default": true
        },
        {
          "id": "speed",
          "type": "slider",
          "label": "Speed",
          "min": 1,
          "max": 10,
          "step": 1,
          "default": 4
        },
        {
          "id": "duration",
          "type": "spinbox",
          "label": "Duration",
          "min": 1,
          "max": 60,
          "step": 1,
          "default": 8
        }
      ]
    },
    {
      "id": "slides",
      "type": "repeatable",
      "label": "Slides",
      "item_label": "Slide",
      "min_items": 1,
      "max_items": 25,
      "controls": [
        {
          "id": "heading",
          "type": "text",
          "label": "Heading",
          "default": ""
        },
        {
          "id": "message",
          "type": "markdown",
          "label": "Message",
          "default": ""
        },
        {
          "id": "image",
          "type": "image",
          "label": "Image"
        }
      ]
    }
  ]
}
```

This example intentionally combines several capabilities. Packages should
declare only the controls and passive `uses` that their scene actually needs.

## 7. Receiving CRS scene state in HTML

CRS-aware HTML receives a versioned scene-state object.

Current message shape:

```json
{
  "type": "chi-rho-scene-state",
  "schema": "chi-rho-studio.scene-state",
  "version": 1,
  "controls": {
    "title": "Prayer Requests",
    "message": "Example text",
    "loop": true,
    "speed": 4
  },
  "resolved_uses": {
    "church.name": "Anytown Church",
    "theme.accent": "#...",
    "theme.text_primary": "#..."
  }
}
```

The browser-side package should validate the message envelope before applying
state.

Example:

```html
<script>
(() => {
  function applySceneState(state) {
    const controls = state.controls || {};
    const uses = state.resolved_uses || {};

    const title = controls.title || "Prayer Requests";
    const churchName = uses["church.name"] || "";

    // Update the scene DOM here.
    console.log(title, churchName);
  }

  window.addEventListener("message", (event) => {
    const state = event.data;

    if (
      !state ||
      state.type !== "chi-rho-scene-state" ||
      state.schema !== "chi-rho-studio.scene-state" ||
      state.version !== 1
    ) {
      return;
    }

    applySceneState(state);
  });
})();
</script>
```

Use bracket notation for dotted passive-use names:

```js
state.resolved_uses["church.name"]
state.resolved_uses["theme.accent"]
```

Do not assume undeclared values will be present.

## 8. Draft Preview

Media Details provides a live Draft preview for editable CRS-aware HTML.

Draft behavior:

- uses the editable source package;
- uses current Media Details values;
- responds to current unsaved control edits;
- resolves currently available Host Church Identity / Theme values declared by
  the package;
- does not implicitly publish a Bake.

Preview controls:

```text
[✓] Draft view    Viewing: Draft    [ Restart ] [ Enlarge ]
```

### Restart

`Restart` rebuilds the currently selected preview.

Use it to replay scenes that:

- have non-looping entrance animation;
- scroll only once;
- otherwise finish an animation and need to be viewed again.

Restart is observational. It does not Save or Bake.

### Enlarge

`Enlarge` opens the currently selected Draft or Baked view in a larger isolated
16:9 preview.

The embedded Media Details preview stays silent. Enlarge also starts silent;
**Enable sound in this preview** is an explicit, temporary choice for listening
to scene audio. Closing Enlarge mutes and retires that preview. The checkbox
does not change the saved scene or Presentation audio.

Enlarge is observational. It does not Save or Bake.

## 9. Bake and Baked view

`Bake Scene` is the explicit publication action.

After a successful Bake:

```text
Bake status: Ready
```

and Draft view may be unchecked:

```text
[ ] Draft view    Viewing: Baked
```

Baked view shows the actual linked published Media artifact. It is not a
simulation of what the next Bake might contain.

If Draft values later change:

```text
Bake status: Needs Re-Bake
```

The old Baked view remains available so the operator can compare the currently
published artifact with the current Draft.

`Re-Bake Scene` replaces the published artifact with a new Bake from the
current editable state.

### What Bake freezes

The current Bake contract freezes:

- effective scene-control values;
- declared Church Identity values;
- declared Theme values;
- required portable local assets such as a declared Church logo;
- referenced operator-selected CRS scene images;
- the HTML package tree required by the published artifact.

The baked artifact is ordinary HTML and does not carry the editable
`crs-scene.json` authoring contract forward as an editable foreign scene.

## 10. Input semantics versus presentation

CRS owns the operator-control semantics. The HTML package owns final visual
presentation.

For literal multiline content:

```json
{
  "id": "message",
  "type": "multiline",
  "label": "Message"
}
```

For content where the operator should be able to express headings, lists,
emphasis, and paragraphs with the CRS-documented Markdown syntax:

```json
{
  "id": "message",
  "type": "markdown",
  "label": "Message"
}
```

For example:

```markdown
## Community announcements

- Sign up for the food drive at the welcome desk.
- Return borrowed equipment after the service.

The rehearsal starts at 5 p.m.
```

CRS sends that Markdown as raw text. The HTML package decides how the heading,
list markers, spacing, emphasis, and other typography are rendered.

Keep visual hierarchy proportional to meaning. A grouping label should
organize related content without accidentally making that group appear more
important than surrounding standalone content.

The operator should not need to type decorative Unicode characters such as
`•`, an em dash, or ornamental separators merely to achieve scene formatting.
When possible, those presentation characters should be generated by the HTML
package from ordinary keyboard-friendly source syntax.

## 11. Authoring guardrails

Do:

- keep package-owned assets inside the ZIP;
- use relative asset paths;
- declare only CRS values the scene actually consumes;
- use stable control IDs;
- provide sensible defaults;
- use `visible_when` only for direct-sibling authoring visibility and remember
  that hidden controls retain their values;
- validate the CRS scene-state message before using it;
- make the HTML usable with reasonable fallback values before the first state
  message arrives;
- make non-looping animation restart cleanly when the document is reloaded.

Do not:

- attempt to instantiate arbitrary Qt / PySide controls from the manifest;
- depend on arbitrary CRS internal Settings keys;
- assume undeclared Church Identity / Theme values are available;
- rely on remote Church logo URLs for Bake portability;
- require the operator to type decorative Unicode just to achieve scene
  formatting;
- use `visible_when` as data deletion, a cross-group dependency, or an arbitrary
  expression system;
- treat Draft Preview as publication;
- treat Baked view as an action that creates a Bake.

## 12. Current versus planned capabilities

Implemented and documented now:

```text
Manifest envelope v1
uses
text
multiline
markdown
Church Identity-aware text references
Saved Link name / URL / QR references
image
checkbox
choice
choice dropdown / radio presentation
slider
spinbox
theme
group
repeatable structured rows
visible_when conditional visibility
live Draft preview
Draft / Baked view switching
Restart
Enlarge
explicit Bake / Re-Bake
Bake status: Not Baked / Ready / Needs Re-Bake
portable baked artifact
portable baked scene-image assets
```

Not part of the stable authoring contract yet:

```text
nested repeatable controls
arbitrary custom native widgets
arbitrary access to CRS Settings or internal workspace state
```

New manifest concepts should be added only when a real scene package
demonstrates the need and the implementation, tests, manual validation,
and documentation agree on one contract.

## Settled Details editing preview

Packages may declare the optional root manifest boolean `settled_preview: true`.
During Draft edits, the transient `authoring.preview_mode` is `settled`; cancel
pending animation and music and display the final readable content. Restart
removes this mode and any repeatable focus before replaying the preview. The
signal is never a saved control or baked/live state. See
[SETTLED_EDITING_PREVIEW.md](SETTLED_EDITING_PREVIEW.md) for the full contract and
reference package versions. Packages without the declaration retain normal preview.

## Visual duration feedback

A manifest may opt into an advisory Media Details duration label with `"duration_estimate": true`. Omission/false preserves existing behavior. The package reports its own current visual run/cycle timing through a Settings-only request/reply message, separate from audio and playback controls. Only bounded numeric data and a fixed status are accepted; this is not a safety or exact-time guarantee. See [SCENE_DURATION_ESTIMATES.md](SCENE_DURATION_ESTIMATES.md) for the request/reply format and channel isolation.
