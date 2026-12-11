# Troubleshooting

[Contents](README.md)

## CRS will not launch

Confirm that you extracted the complete ZIP and that the required Microsoft
Visual C++ x64 Redistributable is installed. Check that `_internal` and
`cef_custom_html_runtime` sit beside `ChiRhoStudio.exe`. Re-verify a suspect
download using [Getting Started](GETTING_STARTED.md#verify-the-windows-download).
For a confirmed CEF permissions problem, the extracted sidecar includes
`cef_custom_html_runtime/stage-windows/prepare_windows_runtime.ps1` for
technical troubleshooting.

## Workspace or catalog unavailable

If CRS reports **Workspace not found** or **Workspace unavailable**,
reconnect the drive and choose **Retry**. To select the workspace from its
new location, choose the existing-workspace option and use
**Open Existing…**. If you are unsure which folder is correct, **Exit** and
locate the backup first.

If a catalog refresh fails, use the installed library and any available
cached list. Retry **Refresh Catalog** when the connection returns. Check
the date, time, connection and catalog address if HTTPS still fails.
Preserve the connection's certificate verification.

## A queue item or output needs attention

Read the queue item's repair tooltip or the open/import report. Install a
missing Bible edition or relink missing Media, then use **Update Selected**
after checking the item. Rehearse it before making it live. If OBS is blank
or stale, follow [Output and OBS](OUTPUT_AND_OBS.md#set-up-obs-browser-source)
for the URL and scene checks.

## Bible database startup recovery

1. In **Bible Database Could Not Open**, record the database path and any
   **Verified pre-migration Bible backup** path. Close all CRS instances and
   any tools using that workspace. Preserve the original workspace and
   database files.
2. If a verified backup is listed, work on a separate copy of the workspace.
   In that copy, set aside the existing Bible database and any matching
   `-wal`, `-shm` or `-journal` files together. Copy the verified backup to
   the database's original relative path, commonly `bibles/bibles.sqlite`.
   Keep the verified backup itself intact.
3. Open the workspace copy and confirm that it opens successfully and its
   expected Bible editions are present before considering any switch.
   If the dialog lists no verified backup, or the copy still fails, preserve
   it and the original and seek support with the reviewed diagnostic.

The corresponding source includes detailed SQLite recovery guidance in
`docs/BIBLE_VERSE_IDENTITY_ACCEPTANCE.md`. Keep a copy of these help files
with your backups for offline access.

[Online Wiki](https://github.com/OSHGP/Chi-Rho-Studio-APP/wiki) for symptom
examples and extended recovery guidance.
