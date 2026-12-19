# Background and Card image collections

An image collection package (`.chirho-bcc` or legacy `.zip`) installs multiple still images into the existing
Backgrounds & Cards libraries. It can contain Backgrounds, Cards, or both.
Use **Settings > Content Libraries > Backgrounds & Cards > Install Packages**.
Select the ZIP filter for legacy collection archives; the default filter shows CRS package extensions. Individual images still use **Add Images**. HTML/CSS scene packages retain their
existing `.chirho-background` and `.chirho-card` formats.

CRS displays each image's `title`. Generated filenames such as `001.png` are
storage names, independent of the title, preset, aspect ratio, or stable ID.
New collection images start **disabled**. Review **Details**, then enable the
images you want eligible for Random. Collection imports do not change scene
styles, Card size/position, fitting, or keyword filters. See
[CARD_PACKAGES.md](CARD_PACKAGES.md) for preset aspect ratios and image fitting.

## Format 1

A ZIP contains one root `manifest.json` and its declared images. One enclosing
folder is also accepted. Extra files, unsafe paths, symlinks, duplicate archive
paths, mismatched image extensions, and undecodable images are rejected.

```json
{
  "schema": "chi-rho-studio.image-collection",
  "format_version": 1,
  "id": "oshgp.harvest-images",
  "title": "Harvest Images",
  "version": "1.0.0",
  "built_by": "Chi Rho Studio Admin",
  "items": [
    {
      "id": "oshgp.harvest-background-001",
      "title": "Fall Harvest",
      "type": "Background",
      "author": "OSHGP",
      "source": "Chi Rho Studio DLC",
      "image_file": "images/001.jpg",
      "description": "Autumn harvest background with warm seasonal colors.",
      "keywords": ["fall", "autumn", "harvest"],
      "license": "",
      "attribution": ""
    }
  ]
}
```

`type` accepts Background or Card, case-insensitively. Collection and image IDs
use 2--64 lowercase letters, digits, dots, underscores, or hyphens, starting
with a letter or digit. Image IDs are unique within the collection. Keep IDs
stable when updating titles or changing generated filenames. Versions use
`major.minor.patch`, optionally with a prerelease/build suffix.

Titles are required and limited to 160 characters. Author is up to 160,
source 300, description 1,000, license/attribution 2,000 each. Keywords are an
array of at most 100 nonempty strings, each up to 80 characters. PNG, JPEG,
and WebP are accepted; CRS measures dimensions from decoded image data.
The manifest may include width/height for information, but they are not trusted.

Limits: 500 images, 200 MiB compressed ZIP, 500 MiB expanded archive, 50 MiB per
image, 40 million pixels per image, and a 2 MiB manifest. The Admin Tool's
existing publication scanner additionally limits unpacked output to 200 MiB.

## Updates, local edits, and portability

For existing image IDs, choose **Replace Existing**, **Skip Existing**, or
Cancel. CRS validates the entire collection before installing any image.
A write failure rolls back image files; library metadata is replaced atomically.
Replacement retains local Enabled/order settings and author, description,
and keyword overrides. A locally renamed image also keeps its name. Collection
updates refresh published content and rights information without renaming IDs.
Changing an item's type moves it to a different library identity; it does not
remove the old item automatically. Removed collection entries are not deleted
from an existing installation.

Content Source, License, Attribution, and Collection appear in image Details.
CRS stores publisher source separately from its Installed/Guest storage origin.
These fields and stable IDs survive Service Plan export, Guest mounting, and
local adoption. Existing Host IDs retain the established Host-wins behavior
when adopting portable Service Plan assets.

Service Plans include the exact images referenced by queued occurrences, plus
used Scene Appearance defaults and fixed Presentation overrides. They do not
include the rest of an image collection, enabled Random pools, or front-tab
working selections. Repeated references to the same image are stored once.
Legacy unassigned Random occurrences are resolved to exact images on export.

## Finding installed visuals

In the main window and Settings > Backgrounds & Cards, the text filter searches
Titles, Keywords, and Descriptions without regard to case. Each comma-separated
term is an alternative; spaces remain part of a phrase. For example,
`Jes,Christma,rustic wood framed` matches an item containing any of those partial
terms or the full phrase in one field. The filter does not search author or
license text.

The main-window keyword checklist selects exact keywords. Checking several
keywords matches any selected keyword; selecting keywords clears typed search,
and typing a search clears the exact selection. All clears both modes.
Filter checklists scroll within a bounded popup and remain open while checking
options. Click outside or press Escape to close them. Settings library type,
source, and sort checklists also remain open between selections.

## Front-tab Random controls

Bible and Hymn Output Visuals have a **Use Random** checkbox below each Card
and Background selector. Media has one below Background; its Output Visuals
group appears only when Media Scene Display is **Large framed media**.
Settings Scene Appearance keeps Random in its existing dropdowns.
Each front-tab Use Random checkbox requires at least two enabled visuals for
its role. With fewer than two it is unchecked and disabled. Enabled in Settings
alone defines Random eligibility. Front-tab search and keyword filters narrow
manual dropdown choices; they do not affect Random or reset its cycle. Disabled
visuals remain available for manual overrides.

Cards share one Random cycle across Bible and Hymns. Backgrounds share a
separate cycle across Bible, Hymns, and framed Media. Each queue addition or
explicit update consumes one unused visual from the relevant cycle. Every
enabled visual is used once before that cycle refills; the first draw after a
refill differs from the last draw of the previous cycle. Changing Enabled
removes ineligible unused choices and adds newly enabled choices without
resetting the other role. Cycles start fresh when CRS restarts.

The dropdown shows the resolved visual while the checkbox stays checked for
further additions. Uncheck it to retain the displayed choice. Each queued
occurrence stores its exact visual, so replaying or selecting it does not reroll
or consume the cycle. Manual choices do not consume a cycle. The operator's
Use Random preferences are saved with the working session.

Clearing the queue resets the front Card and Background selectors to **Use
Default**. Each tab's Use Random checkbox is restored from its Scene Appearance
setting, subject to the two-enabled-item requirement. This reset is saved with
the working session.

Removing the last Bible, Hymn, or Media occurrence resets only that type's tab
to Use Default and its Scene Appearance Random preferences. Removing an item
while others of its type remain keeps that tab's working visual choices.
