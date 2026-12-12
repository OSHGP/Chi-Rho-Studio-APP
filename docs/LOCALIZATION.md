# Localization

Chi Rho Studio loads interface translations from plain JSON files in `locales/` beside the application.

Built-in locales:

- `en-US.json` — English interface and fallback catalog
- Additional languages such as `es-US.json` are installed as optional locale JSON files.

English (`en-US`) is the only bundled, non-removable fallback language. Spanish and all other additional languages use the same optional JSON format and may be installed, updated, or removed.

## Installing an optional language

There are three supported paths:

1. Copy a valid locale JSON directly into `app_root/locales/`. Chi Rho Studio discovers compatible files when it starts or when the Installed Languages list is refreshed.
2. In **Settings → Application**, drag a locale JSON onto **Installed Languages** or choose **Import Language JSON…**. Chi Rho validates it and installs it as `locales/<meta.locale>.json`.
3. Select an available language in Language Manager and choose **Install Selected**. The language catalog supplies direct JSON download paths and can supply a package checksum and file size.

Language changes take full effect after Chi Rho Studio restarts. Saving a language choice or changing Settings pages keeps existing windows in their current layout direction until that restart. Missing translation keys fall back to English.

Updating, replacing, or downgrading the pack for the currently running
interface in Language Manager or by JSON import saves it immediately.
Accepting and closing Settings then requests the usual session-preserving
restart. Installing an inactive pack or canceling a pack operation does not
request a restart. The restart loads keys present in the installed pack.
For example, **Check for Updates…** can still appear in English if the
published language pack does not translate that key.

## Language Manager updates

Language Manager uses the file selected by the translation loader for the
installed version, checksum and review status. After installation, update,
manual import or removal, it rebuilds the table from installed files and the
cached catalog. This table refresh works offline.

The Status column compares the installed pack's `meta.version` with the
catalog's `version` and uses the whole-file package checksums where available.
Matching valid checksums mean **Current** because the bytes already match.
Otherwise, dotted numeric versions compare component by component.
For example, `1.0.10` is newer than `1.0.9` and `1.2.0` is equivalent to `1.2`.
Identical nonempty custom labels can establish equality.

| Comparison | Status |
| --- | --- |
| Older numeric version | Update Available |
| Same version with valid, differing package checksums | Locally Modified |
| Newer numeric version | Newer than Catalog |
| Insufficient or unordered metadata | Installed |

The **Updates available** filter shows only older installed versions. Use
**Install Catalog Version…** to deliberately replace a locally modified,
newer or otherwise incomparable pack when the catalog offers a download.
The confirmation includes both versions when known, warns before a
downgrade and defaults to **No**. CRS asks for consent even when it loaded
the installed pack from a noncanonical filename. Cancel leaves the installed
files intact. Installing the catalog version leaves duplicate locale files
in place.

### Help and operation feedback

| UI control | Purpose |
| --- | --- |
| **ⓘ** | Explains a feature. The single button beside **Application Language** explains Native review, translation completion and version statuses. |
| **View details** | Opens the Library's scrollable, copyable report dialog for operation results and diagnostics. |
| Temporary footer | Gives immediate feedback. Language catalog refresh feedback clears after eight seconds. |

In Language Manager, **View details** appears beside the catalog status after
a refresh completes. Success reports show whether the catalog changed and the
number of catalog entries. Failure reports show the localized summary and
technical diagnostics. Each completed refresh replaces the previous report.
A canceled refresh leaves it available. Open the report when needed, including
after the footer clears. Reports stay in memory for the current Settings
session.

### Catalog refresh history

**Last Checked** shows the most recent completed attempt, including a
failure. **Last Updated** uses the publisher timestamp from the downloaded
catalog. CRS stores the last attempt time and status separately from the
last successful refresh time. A failure with an existing cache preserves its
entries and publisher metadata. With no cache, a failed attempt records
**Unable to Check** and the attempt time without adding a successful refresh
time or publisher metadata. Cancellation leaves the previous status and
timestamps in place. Attempt status survives restart. Older cache files can
use a recorded successful refresh time when it establishes the attempt time.

### Download diagnostics

Bible catalog, Bible package, language catalog and language package download
errors use the active interface locale for recognized CRS messages. Preserve
unknown errors and any underlying technical diagnostics verbatim, including
network and operating-system messages, paths and other diagnostic values.
Language catalog failures show their summary in the temporary footer and put
diagnostics in **View details**, which opens only on request. This localization
uses the existing HTTPS transport (Qt Schannel on Windows and urllib on
other platforms) and leaves verification, cancellation, timeouts and package
integrity checks unchanged.

## Locale file requirements

Start with `en-US.json`, then:

1. Change `meta.locale` and `meta.name`.
2. Keep `meta.format_version` compatible with the current application (format version 3 in this build).
3. Translate values without changing JSON keys or placeholders such as `{reference}`.
4. Save as UTF-8 JSON. CRS also accepts a UTF-8 byte order mark (BOM).

A manually copied malformed or incompatible JSON file is ignored rather than preventing the application from starting.

## Interface direction

Locale format 3 accepts optional `meta.direction`: `"ltr"` or `"rtl"`.
If omitted, CRS uses Qt's direction for the selected language and script.
For example, a Hebrew pack uses `meta.locale: "he-IL"` and may explicitly
declare `meta.direction: "rtl"`. Invalid direction values reject installation.
English fallback strings do not determine the selected locale's direction.

CRS applies direction before constructing the operator interface. Qt mirrors
the interface's layouts, menus, lists, checkboxes, and selectors. Changing the
language follows the existing restart workflow. URLs, paths, technical IDs,
and hexadecimal color fields retain left-to-right entry.

Interface direction is workspace-owned and remains independent of Bible/Hymn
content direction. It does not mirror Preview, Presentation, OBS imagery, or
custom HTML layouts. Bible direction still comes from its translation;
primary and parallel translations may have different text directions.

`tests/fixtures/locales/he-IL.json` is a Hebrew layout-check pack, with English
fallback for untranslated controls. It can be imported through Installed
Languages for development checks, but is not a completed release translation.
The full Hebrew pack must be translated, visually reviewed, and published
through the Admin Tool before release.


## Compact operator controls

See the [translation notes](../language_notes.md) for character targets and
controls that need extra care. Check the rendered width in Qt before
finalizing compact labels.

Main-window operator controls must remain usable on smaller displays as well as in longer translations. For compact buttons and similar controls:

- Prefer short **verb phrases** for the visible label (for example, `Reset Order` rather than a sentence describing the operation).
- Put the fuller behavior/explanation in a tooltip when the short label cannot carry every detail.
- Do **not** validate compact labels with a raw character-count limit. Character widths vary substantially by font, DPI, language, and script.
- Where a hard width budget is necessary, validate the **rendered Qt width in logical pixels** with the active font/style and elide only when that rendered width exceeds the budget.
- Keep `ru-RU` available during development as a Cyrillic stress-test locale so layout pressure is visible before release.

## Built-in Background, Card, and Theme names

Stock Chi Rho Studio visual content uses stable internal IDs and localized display text. For example, a saved Background may remain `single_color` internally while the operator sees `Single Color`, `Один цвет`, or another language-pack translation.

Only Chi Rho Studio built-ins use this display localization. Names and descriptions supplied by imported Background/Card packages or custom/imported Themes are creator-owned metadata and must be shown exactly as supplied. An explicit user rename of a built-in Theme is likewise preserved as a user-owned name. Changing the interface language must not rewrite package manifests, custom Theme names, Service Plans, or the canonical IDs stored in settings.

Use the [compact-control targets](../language_notes.md#character-limits) for
localized built-in names.
