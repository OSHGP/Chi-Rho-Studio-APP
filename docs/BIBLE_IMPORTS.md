# Bible downloads and import formats

## Entering passage ranges

The **Passage** field accepts single-chapter ranges and same-book cross-chapter ranges,
such as `Hebrews 7:26-8:8`. The detailed selectors include **End chapter**.
Cross-book ranges are not supported. Each chapter in the range and both
endpoint verses must exist in the selected translation.

A cross-chapter range is one Service Queue occurrence and may be marked as
the Opening Passage. Its saved verses cover only the planned range. When the
Bible is available, playback loads every complete chapter touched by the range
as its navigation buffer: Next Verse moves from Hebrews 7:28 to 8:1, Home
returns to 7:26, and navigation may move outside the planned range within the
loaded chapters. Opening Passage recall retains its existing start/resume
behavior. If the Bible is unavailable, captured planned verses remain usable.

Parallel Bible matches each verse by chapter and verse number. Service Plans
and TXT/CSV reference imports retain the cross-chapter range as one occurrence.

## Catalog and automatic downloads

The default Bible catalog is maintained separately from CRS in the
[Chi Rho Studio DLC repository](https://github.com/OSHGP/Chi-Rho-Studio-DLC).
The published catalog uses direct-source download URLs and limits automatic
availability to reviewed public-domain eBible content. Translations with regional
public-domain notes require review of the rights statement for the user's location.
Other translations can be installed manually with the appropriate permissions.

In **Content Library → Bible**, **Refresh Catalog** downloads and validates
availability metadata only. It does not download Bible archives. Selecting a
Bible and confirming installation downloads that selected package from the
source listed in its catalog entry. The DLC catalog does not host the Bible text.
**Reset to Default** restores the published catalog address; use **Refresh
Catalog** to load its current entries.

This is the published catalog's availability policy. The automatic install
action also requires an entry marked public domain; entries outside those
categories cannot be downloaded automatically. A custom catalog is
user-supplied metadata, and CRS cannot independently verify its rights claims.
Manual installation remains available for translations obtained with the
appropriate permissions.

## Download checks and content identity

Changing eBible archives do not require fixed catalog SHA-256 values. A provider
may rebuild an archive without changing its Scripture text, so an old package
checksum or byte count is not a durable identity for that Bible. CRS does not
reject an automatic download solely because either value differs from the
catalog. The earlier Certified/signature.txt/GPG proposal is not part of the
accepted download process.

CRS still calculates SHA-256 over the downloaded bytes and stores the resulting
package fingerprint. It uses that value to recognize identical packages. A new
package is parsed into a temporary Bible database, and CRS calculates a canonical
Bible content fingerprint from the normalized Scripture it would store.

- An identical installed package can be reused without another import.
- Matching Scripture content reuses the installed translation even if the archive
  was repackaged; CRS refreshes package/provenance metadata while preserving the
  operator's translation name and abbreviation.
- Distinct Scripture content is installed alongside existing content, with a
  unique abbreviation if necessary. A matching source ID, name, or abbreviation
  alone does not authorize replacement.
- Unsupported or unparseable content is rejected before permanent installation.

These fingerprints identify package bytes and parsed content; they are not
publisher signatures or independent proof of a translation's authenticity,
accuracy, or copyright status.

This eBible policy does not remove checksum verification for CRS-owned DLC
packages. Published DLC ZIPs retain their SHA-256 checksums, and language-package
verification follows the separate language catalog contract.

## Manual installation and permissions

Manual installation supports the formats below. Obtaining a file does not itself
grant permission to display, stream, record, or redistribute its text. Follow the
translation's license and attribution requirements. For translations outside the
public domain, contact the publisher or rights holder when permission or a
suitable import file is needed.

## USFM

A file or ZIP containing `.usfm` or `.sfm` books. The importer reads canonical book IDs, chapters, verses, paragraphs, poetry markers, and visible text while omitting footnotes and cross references from presentation output.

## USFX

A USFX XML file or ZIP. Milestone-style book, chapter, and verse elements are converted into the internal SQLite format.

## Verse per line

Examples accepted by the prototype:

```text
John 3:16 For God so loved the world...
JHN 3:16 For God so loved the world...
```

## Reference-keyed JSON

```json
{
  "John 3:16": "For God so loved the world...",
  "John 3:17": "For God sent not his Son..."
}
```

## Partial and custom collections

No minimum book or verse count is imposed. A collection can contain one verse, a sermon reading list, selected books, one testament, or a complete Bible. References must use recognized canonical book names or three-character USFM codes in the current prototype.

## SQL

SQL import is displayed as a planned fallback but is not enabled in the current prototype because SQL Bible exports vary in schema. A future importer will use explicit schema profiles instead of executing arbitrary SQL.

## Existing translations and safe replacement

CRS uses package SHA-256 and the canonical Bible content fingerprint as strong
identity evidence. Source/catalog IDs, abbreviations, and normalized
name/language metadata are supporting information, not sufficient evidence for
silently replacing Scripture content.

- An exact installed match can offer **Reinstall / Repair**, **Update Metadata Only**, or Cancel.
- A conflicting abbreviation is never overwritten silently. Manual imports may choose another abbreviation or explicitly replace the installed Bible; automatic downloads preserve distinct content alongside it.
- **Update Metadata Only** changes descriptive information without touching stored verses.
- Reinstall/replace parses the incoming package before replacing anything and performs the database replacement in one SQLite transaction. A failed parse or insert leaves the existing translation intact.
