# Bible Reference Import

Chi Rho Studio can import a pastor-authored list of Bible references from a `.txt` or `.csv` file and append the resolved passages to the end of the service queue.

This workflow is intentionally separate from portable `.chirho` Service Plans. Import does not replace the queue, open a Service Plan, or change the current live OBS, Preview, or Presentation output.

## A simple list for the pastor

Enter one Bible reference per line in a `.txt` or `.csv` file. Add a trailing `*` to mark the Opening Passage, as in the Service Queue. A leading `*` also works. A space between the reference and the marker is optional. Use the ready-to-edit [TXT example](../examples/sermon_references.txt) or [headerless CSV example](../examples/sermon_references_minimal.csv).

```text
Psalm 23*
John 3:16
Romans 8:28-30
```

Blank lines and lines beginning with `#` or `//` are ignored. When a line does not name a translation, Chi Rho Studio uses **Settings → General → Application → Default Bible translation**. That preference remains fixed when the operator selects or edits a queued passage in another translation.

Import and the **Bible Passage** field both accept full names, abbreviations, compact references and common chapter/verse separators. For example, `Isaiah 1:1`, `Is 1:1`, `Is1:1`, `Is1.1`, and `Is1;1` all select Isaiah 1:1. Exact source verse labels in brackets retain their literal punctuation.

## Optional translation, layout and notes

Optional fields may be separated by commas, tabs, pipes, or semicolons. The book and passage may stay together or use separate first and second fields:

```text
reference, translation, translation 2, layout, notes
John 3:16, KJV
Romans 8:28-30, KJV, ES1909, side_by_side
Psalm 23, KJV, ES1909, stacked, Closing reading
John, 3:16, KJV, ES1909, side_by_side, Opening reading
```

- **translation** is the primary installed abbreviation, such as `KJV` or `ES1909`.
- **translation 2** is optional. When present, the queued passage uses Parallel display.
- **layout** is optional and may be `stacked` or `side_by_side`. When omitted, the current Bible parallel layout is used.
- **notes** are optional and are stored with the queued passage.

Quote CSV fields that contain the column delimiter or a line break. A quoted note can span several lines, including blank lines and lines that start with `#` or `//`. In a semicolon-delimited table, for example, write `"Is1;1";KJV` to keep the reference together. In headerless rows CRS also recognizes a semicolon inside the first field when it forms a complete reference. For split Book, Chapter and Verse fields, use separate columns as in `Isaiah;1;1;KJV`.

## Header row formats

A CSV or text table may use a `Reference` column:

```csv
Reference,Translation,Translation 2,Parallel Layout,Notes
John 3:16,KJV,ES1909,side_by_side,Gospel reading
Romans 3:23,KJV,,,Sin
```

It may also separate the reference into Bible book and passage columns:

```csv
Bible Book,Chapter,Verse,Translation,Translation 2
John,3,16,KJV,ES1909
Romans,8,28-30,KJV,
Psalms,23,,KJV,
```

Recognized header names include common variations of Reference, Book, Chapter, Verse, Translation, Translation 2, Parallel Layout, and Notes.

If an older full-queue CSV contains a `type` column, Bible rows are accepted and non-Bible rows are skipped. The pastor import remains Bible-only.

### Opening Passage in CSV

Put `*` before or after the reference, with an optional space. This works
in the `Reference` field of a headed CSV as well as in a headerless list.

```csv
Reference,Translation 1,Translation 2,Layout,Notes
Psalms 23*,KJV,ORIGINAL,side_by_side,Opening reading
```

A headed CSV can also designate the passage with `*` in the optional
`Opening Passage` column. The column must be blank or contain `*`, even
when the reference has an inline marker. The column is available with any
supported delimiter.

A full example is available in [sermon_references.csv](../examples/sermon_references.csv).

```csv
Reference,Translation 1,Translation 2,Layout,Notes,Opening Passage
Psalm 23,KJV,ORIGINAL,stacked,"Opening Scripture.
Pause before the next reading.",*
John 3:16,KJV,,,,
Romans 8:28-30,KJV,ASV,side_by_side,,
```

A headed CSV can also omit the translation, layout and notes columns to use
the workspace's default Bible translation.

```csv
Reference,Opening Passage
Psalm 23,*
John 3:16,
Romans 8:28-30,
```

The first marked Bible occurrence becomes the Opening Passage, replacing
any previous designation. Later marked Bible rows are imported as ordinary
passages in file order. This rule applies to both plain lists and structured
CSV. Appending a file with no marked Bible row preserves the existing
Opening Passage and its **Resume at Last Verse** setting. A newly designated
passage has **Resume at Last Verse** enabled by default. Set the preference
in CRS and save it with the Service Plan.

## Exporting queued Bible references

**File → Export Bible References…** writes the Bible passages currently in the queue using the same format accepted by this importer:

```csv
Reference,Translation 1,Translation 2,Layout,Notes,Opening Passage
John 3:16,KJV,,,,
Romans 8:28-30,KJV,ES1909,side_by_side,Promise,
Psalm 23,KJV,ORIGINAL,stacked,Opening Scripture,*
```

The exporter:

- preserves Bible queue order and repeated passages
- preserves the primary translation, Translation 2, layout, and notes, including line breaks
- writes Biblical Source Texts mode as `ORIGINAL` in Translation 2
- writes `*` for the Opening Passage and leaves that column blank for other passages
- skips Hymn, Media, and Transparent Blank items
- shows a scrollable summary of exported and skipped items
- refuses to create an empty file when the queue has no Bible passages

The named translations must be installed when the file is imported. `ORIGINAL` uses the receiving workspace's configured source edition. Last visited verses and runtime verse history are session state and stay out of the CSV. Use a `.chirho` Service Plan to carry the complete queue, exact edition identity, and captured Scripture.

## Validation and summary

Chi Rho Studio reads and validates the complete file before changing the queue. Import fails without adding anything when:

- a reference is invalid or incomplete
- the primary or secondary translation is not installed
- Translation 2 matches the primary translation
- a requested chapter or passage is unavailable
- an unsupported parallel layout is supplied
- the Opening Passage column contains a nonempty value other than `*` on a Bible row

After a successful import, a scrollable summary lists every passage,
selected translation or translation pair, the new Opening Passage when
marked, parsing format, text encoding, default-translation use, and ignored
lines.

The imported passages are appended to the end of the queue. The current queue selection and live output are left unchanged.
