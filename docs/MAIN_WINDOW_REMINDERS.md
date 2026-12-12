# Main Window reminders

## Operator reference

- **Add Before:** insert before the selected queue item, or the active item if
  none is selected. With neither, insert at the beginning.
- **Add Next:** insert after the selected queue item, or the active item if none
  is selected. With neither, insert at the end. An empty queue receives its first
  item. Enter in the Bible tab's **Passage** field performs Add Next.
- **Add to Beginning / Add to End:** place an item at that end of the queue.
- **Update Selected:** save edits to the selected occurrence without taking it
  live. **Update and Take:** save the revision and take it live immediately.
- **Move Up / Move Down** in the queue reorder the selected occurrence.
- **Previous Step / Next Step** below Output / Presentation step within the
  live item: one Bible verse or Hymn section in either navigation mode. For
  Text On cue, hide/reveal one step, including grouped subpoints. They never
  advance the queue at a boundary. Automatic/All at once Text does not use
  these arrow actions. **Return to Start** returns to the planned starting
  verse/section, or restarts Text reveals; it need not mean verse index zero.
- **Show Presentation** opens the Presentation window or brings it forward.
  Fullscreen remains its separate action with the assigned keyboard shortcut.
- **Quick Volume** controls live Presentation and OBS audio together. Its value
  reminder shows the selected percentage even while muted. Taking an item loads
  its saved volume/mute policy. These live adjustments do not edit saved items.
- **Mute Lock** holds mute across takes until unlocked; it resets on application
  restart. It is available after muting. Unlocking it leaves the current item
  muted. The speaker's **Unmute** also clears Mute Lock. Volume adjustments
  alone do not clear the lock.
- **Not in use** marks a disabled player/audio control for the current item.
  A paused video still permits Play. Unknown video duration can disable seeking
  while Play/Stop/Restart remain usable. **Controlled by HTML** means playback
  belongs to the HTML package; permitted HTML audio can still use Quick Volume.
- **Search Visuals:** search titles, keywords and descriptions. Commas separate
  alternatives; spaces remain within a phrase.
- **Adaptive Color:** select text/accent colors from the Card image. Uncheck to
  use the existing image color override.
- **Use Random:** use each enabled visual once before repeating, with the pool
  shared across tabs. Filters affect manual selection, not that pool. At least
  two enabled visuals are required. Uncheck to keep the currently shown choice.
- **Set Opening Passage:** mark one queued Bible occurrence for Quick Recall.
  The next successful Bible Add/Update performs the pending assignment.
  **Resume at Last Verse** returns to its last active verse on recall;
  Home/Return to Start still returns to the planned starting verse.
- **Show Now** takes a Bible reference live without adding it to the queue.
- **Hymn Title Page:** use the Scene default or save a per-occurrence override.
- **Reset Order:** restore the original Hymn section order, remove
  arrangement-only repeats, and re-check the original sections. It does not
  overwrite the reusable Hymn library or take an edited queue item live.
- **Filter by Type** limits the Media list for this session; it resets to All
  at application startup.
- **Clear Contents** empties Text title/body while keeping formatting options,
  reveal settings and Output Visuals. Existing queued occurrences are unchanged.
- **Remember Reveal Position** resumes an occurrence's reveal on return.
  Unchecked starts again. Saved Service Plans always start fresh.

## Follow-up: queue and Controls sidebar

The Main Window queue buttons and the Controls sidebar navigation/collapse
buttons now show short status-bar reminders. Next, Show Selected and Remove
use the current assigned shortcut; Previous takes an item live and does not
borrow the separate select-previous-row shortcut. Remove names the selected
item or divider and changes with the queue selection. Function Buttons retain
assignment, warning and active-scene hover detail, while their separate status
reminder names the button and current assigned shortcut on both sidebar layouts.
The OBS header state and Connect/Disconnect control show separate,
state-dependent status-bar reminders. The state reminder includes any
connection detail. The separate OBS notice icon retains its hover
diagnostics, as do other notice icons throughout the application.

