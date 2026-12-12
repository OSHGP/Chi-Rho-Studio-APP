# Front-facing package help

A Media HTML package can include an optional root-level `tooltip.json` to explain
its operator controls. When that package is shown in Output / Presentation, CRS
shows the existing click-to-show info button immediately beside the heading.
Flexible space follows the button, keeping it with the heading when the control
row expands. Packages without valid help keep the existing appearance.

## Authoring

Choose one of these shapes:

```json
{
  "lines": [
    "Mouse wheel: zoom at the pointer.",
    "Click and drag: move the map.",
    "Double-click: zoom in."
  ]
}
```

```json
{
  "text": "Mouse wheel: zoom at the pointer.\nClick and drag: move the map."
}
```

Each array entry adds a line. Empty strings preserve blank lines, and JSON `\n`
also works inside a string. Text is displayed literally: HTML/Markdown are not
executed or interpreted. Use only `lines` or only `text`, with no other fields.

The package owns this text and its language. For example, the English
Announcements package supplies English instructions; a Russian package supplies
its own Russian instructions. CRS does not translate these files, infer their
language from filenames, or add language overrides. Only the application-owned
accessible name for the info button uses the CRS interface locale.

The file is optional and must be a regular UTF-8 JSON file (a UTF-8 BOM is
accepted). Limits are 16 KiB on disk, 4,000 decoded characters, and 60 lines.
Missing, empty, invalid, oversized or redirected help hides the button without
blocking playback or showing a service-time error dialog.

Include the file inside the HTML ZIP. It must be at the installed package root,
not inside an asset folder. Existing HTML import and Bake copy the file with
the package tree. If adding it to an already-baked source, Re-Bake to publish
the changed package. Existing Service Plan package-tree handling carries the
sidecar; this change does not introduce a new archive or record format.

## Live behavior

Help follows the actual HTML URL in the live state, rather than the Media list
selection or a guessed package ID. Host and Guest URLs therefore keep their
separate package roots, even when installed IDs match. Baked HTML works after
the editable `crs-scene.json` has been removed. Ordinary imported HTML can opt
in too; having controls in Media Details alone does not create help text.

The info button hides for Idle, Blank, Transparent Blank, other content types,
non-HTML media and packages without valid instructions. Changing output clears
or replaces the instructions. The reader uses the existing package URL policy,
rejects redirected files, bounds reads and caches unchanged files. It does not
grant new resource access, forward inputs or synchronize interactive state
between Preview, OBS and Presentation.

## Text-tab help

The Text editor now uses one formatting info button and no duplicate editor
hover help. Reveal Text has its own focused info button. English and Russian
help are updated together.

The right-click menu shows existing Ctrl+B/Ctrl+I/Tab/Shift+Tab shortcuts and
typing hints: heading/list markers followed by Space, and a standalone `---`
followed by Enter. Those hints are display text, not registered QAction key
bindings. Selection rules, document formats, reveal grouping and keyboard
behavior are unchanged.

## Checks

The new checks use standard-library unittest and the existing PySide6 dependency:

```bash
python -m unittest discover -s tests -p test_package_operator_help.py
python -m unittest discover -s tests -p test_text_help_menu.py
python -m unittest discover -s tests -p test_text_format_editor.py
python tests/smoke_test.py
```

Preparation covers real HTML import/Bake, Host/Guest URL separation, file bounds,
cache refresh, literal text, output changes and actual Qt info/menu/Text controls.
The existing Text regression suite is also run during preparation. No CEF rebuild
is required. User checks remain for actual-machine appearance and operation.
