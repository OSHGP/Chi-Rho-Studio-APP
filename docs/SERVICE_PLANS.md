# Chi Rho Studio Service Plans

Chi Rho Studio uses named Service Plans for saving, reopening, moving, and sharing a complete service queue.

## Operator workflow

The **File** menu provides:

- **New → Empty Plan** (`Ctrl+N`)
- **New → Service Plan** (`Ctrl+Shift+N`) when a Service Plan Template is configured
- **Open Service Plan…** (`Ctrl+O`)
- **Recent Service Plans**
- **Save Service Plan** (`Ctrl+S`)
- **Save Service Plan As…** (`Ctrl+Shift+S`)
- **Import Bible References…**
- **Export Bible References…**

**New → Empty Plan** clears the queue, discards the previous underlying live item, stops any active Video playback, and resets OBS, operator Preview, and Presentation to the configured Idle screen.

**New → Service Plan** loads the configured **Service Plan Template** as a fresh unsaved working copy. It honors **Settings → General → Startup & Session → Startup output**, normally taking the first queue item or showing Idle for an empty template. The first save opens **Save As** so the template remains available for reuse.

**Open Service Plan…** replaces the queue and takes the first non-divider item live if it is ready. If that item needs repair, CRS selects it and shows Idle. Use **NEXT ITEM** or **Space** to continue from the selected item. An empty plan or a plan containing only dividers also shows Idle.

Opening a portable `.chirho` package uses the shared background loader. **Open Service Plan…**, **New → Service Plan**, and a configured fresh-launch saved plan read and restore packaged Media on a worker while Qt continues processing events; no temporary load-progress dialog is shown. The current working queue is not replaced until loading succeeds. Ordinary previous-session `session.json` recovery remains immediate.

The window title displays the active Service Plan name. An asterisk marks queue changes that have not been written to the active `.chirho` file. The automatically maintained `session.json` remains separate: it can recover the previous queue at startup, but it is not a named Service Plan and never silently updates one.

**Settings → General → Startup & Session → Start / Exit behavior** supports five choices:

- Restore previous queue / Ask to save on exit.
- Start with empty queue / Ask to save on exit.
- Restore previous queue / Don’t ask on exit.
- Start session with template / Ask to save on exit.
- Start session with template / Don’t ask on exit.

These choices govern **fresh launch** and **normal exit**. Changing the application language is an application-settings action, not a session/Service Plan action: CRS restarts with the current queue and active-plan identity intact and does **not** ask to save because the language changed.

The **Service Plan Template** path is always available in Startup & Session because it is shared by **File → New → Service Plan** and **Start session with template**. Template startup applies only to a **fresh launch**. The selected template is used as a reusable startup source: Chi Rho Studio loads its queue/media, then clears the active Service Plan filename so the template cannot be overwritten accidentally. **File → New → Service Plan** uses the same safe working-copy behavior. The first Save therefore opens Save As. New/unsaved sessions suggest a date-based filename such as `2026-08-28 Service.chirho`, which can be replaced with a Sunday, Wednesday, holiday, or other service name.

Use **Template → New…** or **Template → Edit…** to work on a template. The red **Editing Template** indicator shows that `Ctrl+S` saves directly to the template being edited. **Save As** writes to the chosen file and makes that file the new save target. During Template Edit, the edit session follows the new file. Use **File → Open Service Plan…** to open a file as an ordinary plan. **File → New → Empty Plan** and **File → New → Service Plan** also leave Template Edit mode.

CRS warns before saving to the configured startup template from outside an explicit edit of that template. The warning lets the operator cancel before the file is overwritten. An ordinary **File → Open Service Plan…** of that file uses the ordinary plan workflow and retains this warning on Save.

**Template → Close** clears the queue and returns output to Idle. Closing CRS while editing a template first runs **Template → Close**. If the template has unsaved changes, CRS offers Save, Discard, or Cancel, even when **Don’t ask on exit** is selected. Cancel or a failed Save keeps the editing session open.

If a fresh launch finds an older session still in Template Edit mode, CRS opens the recovered queue as an untitled plan under any **Start / Exit** setting. Keeping the rows in the active queue protects the managed Media they reference during reconciliation and Storage Maintenance. Use **Save As** to keep the recovered plan in a separate file. The normal save warnings report any Media that could not be embedded. The original template is protected against overwrites from this recovery. Until the recovered queue is saved or discarded, normal exit offers **Save As**, **Discard**, or **Cancel**, even with **Don’t ask on exit** selected. **Cancel** keeps the recovered queue open. The configured startup policy resumes after this recovery is resolved.

When possible, CRS also copies the original session JSON to a `session-template-recovery-*.json` file in the workspace and shows its location. This copy contains queue data and references to workspace files. To retry recovery later, work in a copy of the workspace with CRS closed and copy the backup over `session.json` in that workspace copy. Recovery depends on the referenced files still being available.

A language restart always keeps the current working session instead of applying a fresh-launch choice or reopening the template. Workspace changes remain a separate protected workflow and still ask before replacing or moving away from a changed Service Plan. If the configured template is missing, moved, invalid, or unreadable, Chi Rho Studio warns the operator when a workflow needs it; the configured path remains in Settings so it can be repaired. Template paths inside the workspace are stored relative to the workspace root for portable/USB use.

New, Open, Recent, and workspace changes still protect every changed queue. Named plans offer Save / Discard / Cancel; untitled queues offer Save As… / Discard / Cancel.

## Portable `.chirho` package

A `.chirho` file is a ZIP package with this layout:

```text
manifest.json
queue.json
notes.md
assets/
└── media/
    └── <asset-id>/
        └── ...
```

`manifest.json` uses:

```json
{
  "format": "chi-rho-service-plan",
  "schema_version": 1,
  "name": "Sunday Morning",
  "application_version": "<writer version>",
  "queue_count": 8,
  "queue_file": "queue.json",
  "notes_file": "notes.md",
  "required_translations": ["KJV"],
  "assets": []
}
```

`queue.json` stores the exact queue occurrence data rather than rebuilding items from display labels. This preserves:

- Bible text already selected for output
- primary translation and parallel/original-language choices
- stacked or side-by-side parallel layout
- hymn section order, repeats, checked sections, and rendered text
- Media stable ID, kind, title, and source snapshot
- queued Image fit
- queued Video Mute and Loop
- linked or separate OBS and Presentation volumes
- Transparent Blank queue items
- queue item notes

Global Settings, Church Themes, Scene Styles, Presentation appearance, and the live playback clock are not overwritten by opening a Service Plan.

## Save progress and large Media

Saving a portable Service Plan may need to copy large managed videos into the `.chirho` archive. Chi Rho Studio performs that packaging on a background worker and displays a progress window with the current Media item and total bytes copied. The operator window, OBS browser output, Preview, and Presentation continue processing events while the save runs.

Video and Image files are stored without recompression. Their SHA-256 checksum is calculated during the same streaming pass that writes the archive. Custom HTML files are compressed and their package checksum is likewise calculated during that same pass. The finished archive still uses atomic replacement, so an interrupted or failed save leaves the previously saved `.chirho` file intact.

## Media portability

When a queued Media item still has an available managed source in `workspace/media/`, Save embeds it in the `.chirho` package:

- Video and Image include the managed file.
- Custom HTML includes the complete managed HTML folder, including relative CSS, JavaScript, images, fonts, and other local assets.

When Open restores an embedded asset:

1. An available Media record with the saved stable ID and matching content is reused.
2. A matching file checksum is reused when possible.
3. A missing record with the same stable ID is repaired.
4. A conflicting occupied ID is never overwritten; a new Media ID is created.

Opening the same plan repeatedly does not create duplicate Media records when the saved ID or checksum still matches.

A missing or unembeddable Media source is reported as a warning. The queue item is retained rather than silently removed.

## Bible and hymn portability

Saved queue items contain the selected Bible or hymn text, so they remain understandable and can still be displayed even when the destination library is incomplete.

Bible translation database packages are not embedded automatically. The manifest records required translation abbreviations and Open warns when one is not installed. Install the translation to edit or rebuild the passage from the Bible library.

Hymn queue items preserve the rendered sections and arrangement. The hymn library record is still useful for editing, but opening a plan does not discard saved hymn text when the original library entry is missing.

Because the queue contains selected Bible verses and Hymn lyrics, sending a `.chirho` plan to another church shares those texts even without the complete Bible or Hymn libraries. The person sharing the plan must check the relevant permissions and attribution for its Scripture, hymns, media, and installable packages. CRS does not supply or grant rights to that content.

## Recent files and portable workspaces

Recent and active Service Plan paths inside the current workspace are saved relative to the workspace root. This allows the complete application and workspace to move together to another folder, computer, or USB drive.

Plans opened outside the workspace retain their explicit absolute paths. Missing recent files are removed from the menu rather than replaced with hidden or guessed locations.

## Bible reference CSV export

**Export Bible References…** writes a UTF-8 CSV that uses the same columns accepted by **Import Bible References…**:

```text
Reference,Translation 1,Translation 2,Layout,Notes,Opening Passage
```

Only Bible passages are exported, in their current queue order. Repeated passages remain repeated. Primary translation, optional Translation 2, stacked or side-by-side layout, and notes are preserved, including quoted multiline notes. Biblical Source Texts display is written as `ORIGINAL` in Translation 2 and uses the receiving workspace's configured edition on import.

The exporter writes `*` for the designated Opening Passage. On import, the first marked Bible passage replaces the previous Opening Passage and uses the CRS default for **Resume at Last Verse**. An unmarked import preserves the existing designation and its resume setting. The Service Plan stores the operator's explicit resume preference. Runtime verse history stays out of the CSV.

Hymn, Media, and Transparent Blank items are skipped and reported in the scrollable export summary. The command does not create an empty file when no Bible passages are present.

The CSV contains references rather than complete verse text, making it suitable for a pastor's sermon notes and later re-import. Use `.chirho` when the complete service—including Hymns, Media, Transparent Blank, exact Bible text, and occurrence-owned playback settings—must be saved or moved.

See `BIBLE_REFERENCE_IMPORTS.md` for the shared import/export format.

## Package safety

Before reading a Service Plan, Chi Rho Studio rejects:

- absolute archive paths
- `..` path traversal
- symbolic-link entries
- duplicate archive paths, including case-only collisions
- invalid manifests
- unsupported schema versions
- invalid queue structures
- HTML entry points that escape their packaged asset folder

Media is extracted only into temporary staging and then imported through the managed Media library. Existing unrelated Media records are never overwritten by a conflicting packaged ID.
