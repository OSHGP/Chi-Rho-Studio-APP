# Downloadable Bible Catalog

Chi Rho Studio keeps the installed Bible library and manual-import workflow separate from the downloadable catalog.

## User workflow

Open **Settings → Content Libraries → Bible → Automatic**.

- **Catalog address** controls the reviewed catalog source.
- **Refresh Catalog** downloads only the small catalog JSON and runs only when pressed.
- A clean install contains no bundled Bible availability data. Until the first successful refresh, the catalog language list and Available Bible list remain empty.
- After refresh, language filters default from installed Chi Rho Studio interface language packs.
- Greek and Hebrew are included as **Biblical source texts** when those languages are present in the refreshed catalog.
- Language presets can show application languages plus Biblical source texts, application languages only, or all catalog languages. Individual language checkboxes can further narrow the list.
- Language-filter changes use a short debounce so rapid checkbox changes cause one Available Bible list rebuild after the interaction pauses.
- The Available Bible search field combines with the checked language filters and matches Bible names, abbreviations, catalog IDs, and edition text using Unicode-aware case-insensitive search.
- **Download and Install** downloads only the selected Bible directly from its listed source.
- Automatic installation requires an approved public-domain rights status as well as an available download URL. A regional-note entry is approved for U.S. public-domain eligibility but requires review of the linked statement before use elsewhere. A user-supplied catalog does not independently verify its own claims.
- **Manual** installation remains available for user-supplied packages and translations that are not in the reviewed catalog.

The published default catalog is maintained in the separate Chi Rho Studio DLC repository:

```text
https://raw.githubusercontent.com/OSHGP/Chi-Rho-Studio-DLC/main/catalogs/bible-catalog.json
```

The Catalog address can be changed for local testing or a user-supplied catalog. **Reset to Default** restores the published address; **Refresh Catalog** loads its current entries.

If refresh fails after a previous successful refresh, Chi Rho Studio keeps using that cached catalog. If no catalog has ever been refreshed, no availability list is shown. Installed translations remain available offline.

## Hosting model

The DLC repository stores reviewed catalog metadata only. It does not host the Bible ZIP files.

A typical catalog entry points directly to eBible.org:

```json
{
  "id": "eng-kjv",
  "name": "King James Version",
  "abbreviation": "KJV",
  "language": "English",
  "language_code": "eng",
  "direction": "ltr",
  "scope": "Full Bible",
  "source": "eBible.org / CrossWire Bible Society",
  "format": "USFM",
  "download_url": "https://ebible.org/Scriptures/eng-kjv_usfm.zip",
  "rights_status": "public_domain_with_regional_note",
  "license": "...",
  "rights_url": "https://ebible.org/find/details.php?id=eng-kjv",
  "downloadable": true
}
```

When the user installs that entry, Chi Rho Studio downloads the selected package into a temporary directory and calculates its SHA-256. Optional catalog checksum and file-size values are compared when supplied, but a difference alone does not reject the download. CRS parses the package into a temporary Bible database and compares its Scripture content identity before installing or reusing a translation. Temporary files are removed when the check finishes. See [Bible downloads and import formats](BIBLE_IMPORTS.md) for the full identity and failure rules.

Absolute direct-source URLs are preferred. Relative package URLs remain supported for an explicitly approved self-hosted package, but they are not the normal eBible workflow.
