# Bulk import results

Bulk Media, Hymn, Background/Card package, image-collection and direct-image
imports use a compact result count beside a View details button. The library
page does not expand with the number of imported names.

View details opens a resizable dialog with a read-only, scrollable, copyable
plain-text report. It retains completed names, reused Hymns, skipped items,
failure reasons and notices. Failures and review notices open this combined
report automatically. Successful batches without notices leave the library page
unobstructed. Closing the dialog retains the report for reopening until a new
import or ordinary status update replaces it; results are not persisted across
Settings sessions. The Hymn failure report retains View Example.

Completed counts refer to imported records: a component package contributes one,
an image collection contributes each imported/replaced image, and Hymns contribute
each imported hymn. Skipped image-collection records are counted separately.
Declining or canceling an entire package counts that package once as Declined.
Skipped is reserved for automatic exclusions, such as collection Skip Existing.
Recognized/reused Hymns remain Already in library and are not counted again as
Declined or Skipped. New records are labeled Added (packages remain Installed).
Each record appears in only one outcome category; notices are additional information.
Declined appears in summaries only when the importer offers that choice. Hymns,
Media and direct images omit it; canceling their file picker is not a result. Reused Hymns and
notices have separate counts and are not failures. Read the report for mixed batches.

Security/worker permission and replacement decisions remain before installation.
High graphics-demand notices remain before installation. Theme compatibility
information is retained in the combined report. Images keep their existing
Enabled behavior; collection guidance remains in the report.

Bible, Theme and Language installation currently accept one selection at a time
and retain their existing interfaces. This change does not add bulk installation
or change import formats, resource validation, ownership or queue behavior.

## Verification

```bash
python -m unittest discover -s tests -p 'test_bulk_import_results.py' -v
python -m unittest discover -s tests -p 'test_component_graphics_demand.py' -v
```

Ten focused preparation checks pass with Qt 6.11.2 offscreen. They exercise the
shared widget and extracted production importer methods with service stand-ins;
they do not boot the complete Settings dialog or CEF. Light/Dark sample layouts
were rendered and inspected. Actual-machine visual/playback checks remain open.

On the test machine, try a large package batch and reopen View details; verify
the table remains usable and all names are present. Try a mixed-validity Media
batch, duplicate/review Hymns, direct images and collection Skip Existing. Check
that errors remain visible, permissions/replacement prompts still work, later
status updates clear old details, and Light/Dark/small-window layouts are usable.
Keep existing Preview, OBS, Presentation and Guest ownership behavior intact.

## Removal confirmations and results

Media, Hymns and Backgrounds & Cards use the same resizable, plain-text details
window for their removal confirmations and reports. The confirmation lists every
selected removable item in a read-only scrollable area. No is the default; No,
Escape or closing the confirmation performs no removal and retains the earlier
report. Built-in components and protected Host/Guest items retain their existing
removal restrictions. Bible, Theme and Language removal retain their existing
single-selection interfaces.

After confirmation, the page shows `Removed: N; failed: M.` with View details.
Skipped and Notices counts appear only when nonzero. The report lists successful
removals, skipped records and failure reasons. Failures/notices open it
automatically; a successful batch leaves the page unobstructed. Closing and
reopening retains the snapshot; a later operation or ordinary status update
replaces it, just as with imports. Queued Media retention, detached records,
Hymn lyric snapshots, component fallbacks and Guest ownership keep their existing
paths. Thumbnail cleanup errors after successful removal are reported as notices
so the item is not counted as both removed and failed, and component fallback
repair still runs.

```bash
python -m unittest discover -s tests -p 'test_bulk_*results.py' -v
```

Twenty-two focused checks pass in the assistant's Qt 6.11.2 offscreen environment:
12 existing import checks and 10 removal checks. Removal handlers execute from
production source with service stand-ins; this does not boot Settings or CEF.
Actual-machine removal acceptance remains open: try a disposable batch in each
of the three libraries, cancel first, confirm and check names/counts, reopen the
report, replace it with another operation, and inspect Light/Dark/small-window
scrolling. Exercise real failure handling only when a normal failure is available.

The user passed collection Skip Existing without duplicates, unchanged report
reopening, replacement by a new import, and Light/Dark/small-window readability
on 2026-10-21 before this removal extension. Preserve that evidence; the shared
dialog refactor requires a focused import report smoke check.

## Acceptance -- 2026-10-22

User passed the four shared-removal checks and the subsequent import-details smoke check for package installation, Add images, Media Image/CRS HTML/video and multiple Media imports. English/Russian small-window visuals passed. Earlier pending-check paragraphs describe preparation; this acceptance supersedes them for those tested paths. Real failure/Guest/queue coverage is not inferred from stand-ins.
