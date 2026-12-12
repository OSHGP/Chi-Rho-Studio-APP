# CRS shortcuts in Package Controls

Selecting Package Controls keeps the main window's configured operator
shortcuts available. F1–F12 activate their Function Buttons, Space takes the
next queued item, and output/queue navigation uses the same CRS callbacks and
content boundaries. These keys also work when the active content has no
package controls. This does not add keyboard commands to imported packages.

Controls has its own window-scoped Qt shortcuts copied from the current CRS
bindings. Editing or clearing a binding refreshes an already open Controls
window. File and Presentation commands reuse the actual menu actions and their
enabled states. The existing application-wide focus escape and Settings action
are not duplicated. Typing, item-list navigation and context-specific commands
retain their main-window guards. Space cannot also press a focused package or
Close button while assigned to Take Next. Escape still closes Controls.

Function Buttons and navigation leave focus in Controls. Ctrl+F opens the
Bible tab and focuses the **Passage** field in the main window. Ctrl+Shift+P
returns focus to Output. Both actions follow the configured keys. The output
navigation indicator includes Controls focus while eligible Bible/Hymn/Text
content is live.

## Desktop acceptance

1. Click a package control, then use assigned F1–F12 buttons to recall a Hymn
   and a map. Keep Controls selected and press Space to take the next item.
2. On a Hymn or Bible, use Up/Down, Page Up/Page Down and Home. Use Ctrl+Up/Down
   to select queue items and Ctrl+Enter to take the selected item. Existing
   content boundaries still apply. Ordinary package clicks must still work.
3. Close/reopen Controls and try again. Check a changed shortcut if convenient.
   Typing in a main-window input and working in another dialog must retain
   their normal behavior.

Preparation exercises 13 real Qt keyboard-event tests on the actual Controls
window, including all function keys, Space with package/Close/scroll focus,
both Enter keys, custom/cleared/rebuilt bindings, focus transfer, menu action
state, typing/list/modal guards, empty Controls and Escape. Offscreen tests do
not establish KDE/Wayland desktop acceptance. No native helper rebuild,
package update or Re-Bake is required.
