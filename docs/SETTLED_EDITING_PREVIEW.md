# Settled editing preview

Packages can opt in to a settled Details editing state for Draft Preview.

## Operator behavior

- Opening Details retains the previous playback behavior.
- A control value change enters the silent editing state and selects Draft.
- Announcements automatically selects the repeatable row containing the edited
  field. Selection tracks the row object when reordered. Show in Preview also
  enters the editing state, including for a disabled slide.
- Announcements cancels transitions and shows the selected slide fully rendered.
  Global edits without a row selection hold the current available slide.
- Prayers shows the final readable scroll position of a non-looping run; short
  content remains at the top. Font completion and resize recompute that position.
- Tithes shows its completed intro layout with a still, readable ticker.
- Both preview sizes receive the same authoring state through their existing
  isolated channels. Ordinary edits use the existing 45 ms update debounce.
- Restart clears editing and row focus, replaces preview sessions and starts the
  full sequence again. The selected preview audio device, volume and sound opt-in
  continue to apply. Editing again returns to the settled state.
- The editing note wraps below the toolbar rather than widening its button row.
- Prev/Next loads the next item's normal preview. No editing flag is saved/baked.

## Package contract

A package declares `"settled_preview": true` at the root of `crs-scene.json`.
The optional value must be boolean. Absence/false retains existing behavior.
For Details Draft only, CRS adds the transient state member:

```json
{"authoring": {"preview_mode": "settled", "repeatable_focus": {"control": "slides", "index": 2}}}
```

`repeatable_focus` is optional and uses the existing authoring contract. The
package should cancel pending animation/music, render edited values at its final
readable state and remain silent. Normal state without `preview_mode: settled`
plays normally. Restart clears the flag and row focus before creating the session.
This is an opt-in authoring convention, not a security capability or a universal
way to infer arbitrary HTML's final state. Existing unsupported packages keep
playing as before. Authoring is excluded from the public saved/baked state schema.
