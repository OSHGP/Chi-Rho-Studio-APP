# Hymn library and text import

Chi Rho Studio stores installed hymns in `hymns/hymns.sqlite` inside the active workspace. SQLite is internal storage; the human-editable interchange format is UTF-8 text. Both `.md` and `.txt` use the same syntax.

## Chi Rho Studio hymn text format

```text
Title: Example Hymn
Author: Example Author
Language: English
Rights: public-domain
Hymnal: Church Hymnal
Number: 42

# Verse 1

First line of the verse.
Second line of the verse.

# Chorus

Chorus lyrics.
```

Recognized metadata includes Title, Alternate Title, Author, Composer, Tune, Language, Rights, Source, Attribution or License, Tags, Hymnal, and Hymn Number. The number aliases `Number:`, `Page:`, and `Page Number:` are also accepted.

Section headings accept `#Verse1`, `#Verse 1`, and `# Verse 1`. Use `#> Chorus` to repeat an earlier section. Use `\#` when a lyric line must literally begin with `#`.

## Localized import labels

English metadata and section names are always accepted. Installed language packs
may add aliases under `hymn_import.metadata` and `hymn_import.sections`, mapping
canonical field/type names to arrays of accepted labels. These structured values
are import vocabulary, separate from interface labels. Import recognizes all
installed packs regardless of the current interface language. Missing aliases
keep English behavior; ambiguous translated aliases are ignored, and aliases
cannot redefine English labels. Longer matching aliases take precedence.

For example, the Russian pack accepts:

```text
Название: Пример гимна
Автор: Пример автора
Язык: Russian
Номер: 42

# Куплет 1
Текст куплета.

# Припев
Текст припева.

#> Припев
```

`Куплет` maps to `verse`, `Припев` to `chorus`, and `Рефрен` to `refrain`.
CRS preserves the original section labels and lyrics; it does not translate them.
Numbered headings may include or omit a space. Custom headings stay Custom.
The same aliases work in the hymn editor, standalone text imports, and Hymnal ZIP
members. Manifest metadata aliases are accepted too, while format/version values,
ZIP structure, repeat syntax, and canonical English export metadata stay unchanged.
Russian compatibility aliases are supplied for older installed Russian packs;
newer pack entries take precedence over the compatibility supplement.

## Canonical export and accepted import forms

CRS exports one consistent format while accepting simpler hand-authored input.

| Item | Canonical CRS export | Accepted import forms |
|---|---|---|
| Standalone Hymn number | `Number:` with its own `Hymnal:` | `Hymn Number:`, `Number:`, `Page:`, or `Page Number:` |
| Hymnal member number | `Hymn Number:`; collection comes from `hymnal.md` | The same four number labels; a member's `Hymnal:` is ignored |
| Lyric sections | `# Verse 1`, `# Chorus`, and other named headings | Spacing after `#` is optional, as in `#Verse1` |
| Repeated sections | Lyrics written out at each occurrence | `#> Chorus` repeats the most recent earlier section with that name |
| Manifest format/version | `Format: Chi Rho Studio Hymnal` and `Version: 1` | May be omitted; non-empty values must be supported |
| ZIP layout | Root `hymnal.md` and `hymns/` with `.md` members | One wrapper directory is accepted; members may be `.md` or `.txt` |

Write metadata before the first section heading or repeat marker. Metadata keys
are case-insensitive. Headings and repeat markers start at the beginning of the
line. Unknown metadata keys are ignored. `Attribution:` and `License:` are
alternative labels, not a literal `Attribution/License:` key.

Exports escape lyric lines beginning with `#` as `\#`, preserving them as text
on reimport. Repeats are resolved to concrete lyric sections during parsing;
exports do not need to preserve the original repeat shorthand.

## Authoring hymns in CRS

CRS includes a lightweight Hymn editor in **Settings → Content Libraries → Hymns**.
Use its metadata fields for the title and other details, and its lyrics editor
for headings and lyric text. Title and lyrics/sections are required; other
metadata can be filled in when available.

The editor uses the same section parser as CRS text import. The human-editable
CRS authoring standard is the key/value text format shown above; YAML/frontmatter
is not required. A standalone authoring tool is a possible project after CRS
publication, not unfinished work in the built-in editor.

## Importing hymn files

In **Settings → Content Libraries → Hymns**:

- **Import Files…** accepts CRS `.md` / `.txt` hymn files and OpenLyrics `.xml` files.
- **Import Files…** supports selecting multiple hymn files at once.
- One malformed file does not stop the rest of a batch.
- If a file fails to import, **View Example** inside the import report
  shows the [individual hymn template](../examples/hymn_template.md), the
  [Hymnal ZIP example](../examples/hymnal_zip_example.md), or both, depending
  on which inputs failed. The examples open inside Chi Rho Studio.
  **Open Example Folder** shows the original files in the file manager.
- A canonical identity match reuses the installed Hymn instead of creating a duplicate. If that file carries another hymnal/page reference, CRS preserves that reference on the existing Hymn.
- Same title or page number alone is never enough to collapse two different Hymns.

OpenLyrics uses this same batch-import path. OpenSong can later enter through it rather than becoming a separate library system.

## OpenLyrics import

Chi Rho Studio imports OpenLyrics XML using the standard `http://openlyrics.info/namespace/2009/song` namespace. The importer accepts version 0.8 files and 0.9-format files used by current OpenLyrics documentation/tools.

OpenLyrics is richer than the current CRS Hymn record, so import is intentionally normalized rather than lossless:

- The selected title, lyric author(s), composer(s), language, copyright/attribution, CCLI song number, publisher, keywords/themes, and songbook references are preserved where CRS has a sensible home for them.
- Every OpenLyrics songbook reference is retained in the Hymn database. The first reference remains the normal displayed Hymnal/Number.
- `verseOrder` becomes the concrete CRS section sequence, including repeated sections. Unreferenced lyric sections are appended so lyrics are not silently dropped.
- One lyric language is selected per imported Hymn. Translations and transliterations are not mixed into a single CRS lyric record.
- Chord markers, lyric comments, and instrumental-only parts are not placed in congregation lyric text. `<br/>` line breaks and visible formatting-tag text are preserved.
- OpenLyrics copyright text is preserved as attribution. CRS marks rights as `public-domain` only when the source explicitly says `Public Domain`; otherwise rights remain `unknown`.
- Metadata with no current CRS field may not round-trip losslessly.

OpenSong remains a candidate for the same normalized external-import path.

## Exporting and importing a Hymnal

**Export Hymnal…** exports an entire named Hymnal collection, independent of the current search, highlighted row, or checked Hymns. The selection dialog is populated from Hymnal references stored in the library. Long titles are shortened only on screen; hover to see the full title. Long suggested filenames are shortened with a stable suffix, while exported collection metadata retains the complete title.

The result is a CRS Hymnal package (ZIP format). The default extension is
`.chirho-hymnal`; choose the separate ZIP filter to save a legacy `.zip` package:

```text
Revival Praises (1907).chirho-hymnal
├── hymnal.md
└── hymns/
    ├── 0001.md
    ├── 0002.md
    └── ...
```

`hymnal.md` owns the collection identity and package metadata:

```text
Format: Chi Rho Studio Hymnal
Version: 1
Title: Revival Praises
Edition: 1907
Publisher:
Language: English
Rights: public-domain
Source:
Description:
```

Database row IDs and UUID-style internal identity are never written to Hymnal package files. CRS exports always write `Format` and `Version`. For hand-built packages, non-empty `Title` and `Language` are required; `Format` and `Version` may be omitted, but when present they must be supported.

Each file under `hymns/` is a human-editable CRS Hymn document. Inside a bulk package the collection comes from `hymnal.md`, so the Hymn file uses `Hymn Number:` instead of repeating `Hymnal:` / `Number:`. The filename is organizational only; `Hymn Number:` inside the file is authoritative. CRS exports use zero-padded numeric filenames such as `0001.md`.

A minimally valid packaged Hymn has a non-empty `Title:`, a page/number field, and at least one non-empty lyric section. CRS export writes the canonical `Hymn Number:` field, but hand-built imports also accept the `Number:`, `Page:`, and `Page Number:` aliases. A leftover per-Hymn `Hymnal:` line is tolerated and ignored because `hymnal.md` is authoritative for the collection. Package-level `Language`, `Rights`, and `Source` act as defaults when an individual Hymn omits them or leaves them blank.

For convenience, import also accepts the common “ZIP the containing folder” layout, with one wrapper directory around `hymnal.md` and `hymns/`. Filenames and folder names remain organizational only; the page/number inside each Hymn file is authoritative.

**Import Files…** also accepts CRS Hymnal `.chirho-hymnal` packages by default. Choose the ZIP filter for legacy `.zip` packages. Import uses the normal semantic Hymn identity pipeline:

- an identical installed Hymn is reused and receives the imported Hymnal/Page reference;
- a genuinely different Hymn is installed alongside it;
- one malformed Hymn does not abort the rest of the package;
- the normal import summary reports **Imported / Already in library / Failed**.

If `Edition` is present and is not already represented in `Title`, CRS uses a collection label such as `Title (Edition)`.

Standalone `.md` / `.txt` Hymn import remains unchanged. Standalone Hymn export remains self-contained and continues to write its own `Hymnal:` and `Number:` fields.

## Rights

Chi Rho Studio does not grant permission to use imported or manually entered hymn lyrics. The user is responsible for verifying permission for display, recording, streaming, reproduction, and distribution as applicable.

The `Rights` and `Source` fields in `hymnal.md` are defaults for individual Hymns that omit them. A collection may contain songs with different rights, so set any exception on the individual Hymn. Exporting a Hymnal ZIP copies the lyrics and metadata; it does not grant permission to share that ZIP.


## Hand-authored Hymnal minimum

CRS exports the fuller canonical Hymnal format, but a person creating a Hymnal
ZIP by hand only needs a small amount of metadata.

Minimum `hymnal.md`:

```text
Title: Revival Praises
Language: English
```

Minimum Hymn file:

```text
Title: Amazing Grace
Hymn Number: 42

# Verse 1

Amazing grace...
```

Inside a Hymnal ZIP, every Hymn requires a `Title`, a collection number, and at
least one non-empty lyric section. `Hymn Number:` is the preferred long-form
label. For easier hand-authored imports, CRS also accepts `Number:`, `Page:`,
and `Page Number:`.

The member filename, such as `0001.md`, is organizational only. The number
written inside the Hymn file is authoritative.

Additional Hymn and Hymnal metadata is optional for hand-authored imports and
preferred when it is available. CRS exports the fuller canonical form.


### Import review warnings

A Hymnal member can import successfully while still containing something that
deserves review. CRS reports these separately from failed imports.

High-confidence review warnings currently include:

- a bare `#>` repeat marker with no section name; CRS ignores that malformed
  marker rather than guessing whether it meant Chorus or Refrain;
- an escaped line such as `\#Verse 3` that looks like a section heading; CRS
  keeps it as lyric text but warns that the structure may be unintended.

Warnings do not increase the failed-import count. A named repeat such as
`#> Refrain` that does not match an existing section remains an import error.
