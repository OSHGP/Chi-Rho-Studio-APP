# Text tab -- first implementation

Baseline: application branch 0.15.1jp, commit b74523c.
Service Plans containing Text require Text-capable CRS on the receiving machine.

## Authoring

Each Text page belongs to one service-queue occurrence. Title always labels
that queue item. Optional Show Title also displays a separate header above the
body. Title alignment is independent of Text alignment and is disabled while
Show Title is off. Old items default to hiding their title. Add another queued
Text item for another page; there is no separate Text library.

The editor displays restricted formatting: headings 1–3, bulleted/numbered
lists, horizontal lines, blank lines, bold and italic. Select text and use the
right-click menu. Bold/Italic affect only selected characters; paragraph commands
affect paragraphs touched by the selection. Formatting commands are disabled
without a selection. Horizontal line is an insertion action at the cursor
(after a selection without deleting it). Standard cut/copy/paste/undo still work.

Typing #, ##, ###, *, -, + or a numbered marker followed by a space starts the
corresponding heading/list. Paired **bold**, *italic* and ***both*** shortcuts
format when their closing marker is typed at the end of a paragraph. A standalone
--- followed by Enter becomes a horizontal line. Backslash escapes punctuation:
\* displays a literal star, and \--- stays text rather than a rule. Saved text
uses the same restricted source syntax, not arbitrary rich HTML.

Paste reads the clipboard's plain text and interprets the same restricted
formatting syntax as saved Text: headings, lists, horizontal lines, bold and
italic. Blank lines and backslash escapes are preserved. Bare # or ## without
heading text remain literal. HTML, links and images never become active content;
external fonts and colors are not imported. A structural marker pasted in the
middle of a paragraph starts a new paragraph; ordinary inline paste keeps the
surrounding paragraph style. One Undo reverses the entire paste.

Direction follows the first strong content character independently of UI language.
The direction dropdown is removed. Existing saved LTR/RTL overrides are preserved
when editing/updating those legacy items; clearing the editor starts new content
in automatic direction. Start/Left/Center/Right alignment remains available. Text
alignment includes body headings. Lists align as content-sized blocks while
markers stay beside their text; nested indentation follows reading direction.
Title alignment does not change the body. The Text info button explains formatting;
the editor has no duplicate hover help. A separate info button beside Reveal Text
explains reveal behavior. The context menu's right column shows localized typing
hints for headings/lists/rules and the existing Bold/Italic/indent shortcuts.
Typing hints describe a sequence of input, not additional application shortcuts.

Hover tooltips are brief reminders. Clicked info buttons provide compact, spaced
reference notes; the wiki contains fuller explanations and examples. The Text
formatting note retains literal examples such as \* and \--- and describes
automatic font reduction without promising a fixed line-count threshold.

### Keep slides short (wiki guidance)

Keep each Text slide focused and brief. The user observed font reduction stop
at roughly 13 lines on a Large card in their current setup while adjusting test
content. This is a setup-specific observation, not a fixed threshold: headings,
blank lines, wrapping, line spacing, Theme fonts and card geometry affect fit.
The renderer measures the complete document against the available height and
reduces font size when needed, down to its existing minimum. Check the preview
and split longer content into another queued Text item. The fully revealed text
must fit on the card; the existing 20,000-character safety bound remains.

## Reveals

- All at once displays the whole item immediately.
- On cue initially displays leading headings. Down reveals one main point and
  its nested subpoints; Up hides that group. A normal text line is its own cue.
  A heading after body text is also a cue. Blank lines never consume a cue.
- Automatic uses the configured seconds between points, including the delay
  before the first point. It stops at the final point. It does not advance the
  queue or loop. Arrow cues are disabled in this mode.
- Horizontal lines reveal with the next content cue, or the preceding cue if trailing. They do not consume a cue. A shown Title remains visible throughout.
- Top restarts manual/automatic reveals. Space/Next Item crosses the queue boundary.

The whole document is laid out and fitted before reveals. Opacity keeps hidden
points in place; a 220 ms fade reveals/hides rows. Reduced-motion browser
preferences disable the fade. Text that cannot fit at the renderer's minimum
font size needs splitting into multiple items; no automatic page splitting is added.

Automatic progress is app-owned, sampled under the OutputState lock. All outputs
and late joiners receive the same step, rather than starting independent clocks.
Idle, Blank, Transparent and hidden text pause the timer; resuming continues
the remaining interval. Returning to a queued Text occurrence restores its step
and starts a fresh interval; editing its content/reveal settings resets it.
Top always starts over. Runtime reveal steps are excluded from the Service Plan
digest and archive. Opening a saved plan starts at its initial reveal state.
Session restore may retain the working session's runtime position, like Opening Passage.

Text Scene has its own Theme, Card/Background defaults, typography and OBS mapping
under Appearance. Item alignment is controlled on the Text tab. Presentation
continues to use its own Theme/component follow/fixed policy. Explicit queued
visual choices use the existing dependency packaging and Guest lifetime rules.
Random is resolved when the item is added/updated, not on every reveal or take.
Thumbnails show the complete text independently of live reveal progress.

## Preparation evidence and limits

23 selected Python checks pass, including real Qt 6.12 editor/SceneStyleEditor
widgets and queue handlers, manual/automatic/paused/late-join state, returning
progress, edited-content reset, isolated thumbnails, locale keys/placeholders,
Service Plan round trips, and existing portable visual/Hymn/presentation checks.
Node checks exercise production Text DOM construction, persistent nodes across
cues, nested groups, reverse cues, literal HTML, RTL markers, blank rows and the
syntax of the complete renderer. The existing Single Color bridge suite passes.
Python compilation and patch whitespace/application checks are also required
before delivery.

These checks do not establish actual output geometry, animation appearance,
CEF 151, OBS transitions, Presentation process playback, audio handoff or Guest
UI acceptance. The browser runtime was unavailable in preparation. No QtWebEngine
runtime is added to CRS. User runtime is Qt 6.11.2; preparation used Qt 6.12.0.

Two older Opening Passage test modules fail during collection on the unchanged
b74523c snapshot as well: test_foreign_opening_passage_contract.py expects a
retired TODO phrase, and test_opening_passage_one_shot_contract.py expects an old
exact method signature. An exploratory run of test_settings_deferred_pages.py
also found stale fixture dependencies (missing scene_scroll_mode and page-attachment
stand-ins); the corresponding production methods are unchanged. These old
fixtures are not changed or counted as passing in this patch.

## Alignment/help follow-up

The user reported Reveal works. That pass stays accepted. The detached list
marker visible in the initial screenshot is corrected by aligning a content-sized
list block rather than centering text inside a full-width flex row. Check the
same short numbered point at Center, Left, Right and RTL Start; the number should
stay beside its point. Check a longer wrapped point and nested points too.
Confirm the Text info button shows the formatting help with blank lines between
sections, and Reveal Text has its own help. The editor has no hover duplicate.
The follow-up has 17 passing focused model/Qt checks and renderer DOM/syntax
checks; actual geometry/appearance remains an actual-machine check.

## Actual-machine checklist

1. Add the Good Samaritan example below as On cue. Confirm the heading starts
   visible, Down shows the main point and its child together, Up reverses and
   Top restarts. At the end, further Down must not take the next queue item.
   Check both a wrapped point and two consecutive empty lines.
2. Check Preview, Presentation and OBS together. No point should shift or resize
   during reveals. Refresh OBS/open Presentation partway through: the current
   reveal should appear. Verify All at once and Automatic (for example 2 seconds),
   Idle/Blank/Transparent pause/return, completion and Top restart.
3. Return between Text, Opening Passage and supporting Scripture. Opening Passage
   must retain its accepted behavior; Text resumes its reveal position. Try two
   separate Text occurrences containing the same text. Update Selected must leave
   live output alone; Update & Take deliberately shows the new content.
4. Test Text Scene Theme/typography/OBS mapping, Card/Background overrides and
   Random. Check Presentation fixed/follow and differing 16:9/4:3 appearance.
   Repeat with Hebrew/Arabic plus an English reference, Start/Center alignment,
   an explicit direction override and an RTL interface when available.
5. Save/reopen/restart a Service Plan containing Bible, Hymn, Text and Media.
   Text content/settings/visuals survive; a reopened plan starts at its opening
   reveal. Check queue insertion/reordering/repeated Add and thumbnails.
6. After Host acceptance, test that Full Service Guest carries the Text and its
   visuals temporarily, Host libraries/settings stay unchanged, Guest Save As
   retains content/ownership, Close releases temporary assets, Open as Local
   adopts required visuals, and Scripture Only excludes Text. Finish with a
   short Video/HTML audio handoff check in Presentation/OBS.

## Sample

```markdown
### The Good Samaritan

1. The question
   1. *State the Question*
2. The parable
3. The lesson


**A note below the outline**
```

## Restricted formatting follow-up

Prepared against the supplied Text sources and original Text patch on b74523c.
The installer updates only the Text editor/model, the scoped Text renderer
function/CSS and selected locale keys; unrelated local application changes stay
in place. No CEF helper rebuild is required. Real Qt 6.11.2 tests cover selection
scope, restricted Markdown paste, escapes, list/blank-line round trips, undo/redo, typing
shortcuts and title settings. Node tests exercise the production DOM builders.
These are preparation checks, not actual CEF/OBS/Presentation visual acceptance.

Try Show Title with opposite title/body alignments; right-click-format a selected
word and selected paragraphs; insert a line; paste styled content; use literal
\* and \---; save/reload the item; and reveal it in all outputs. Confirm rules
stay with their content, title stays visible and nothing moves during reveals.

## Editor workflow follow-up

Text + info help now sits outside the editor border, matching Output Visuals.
Clear Contents beside it empties only the editor title/body and resets new content
to automatic direction. It retains Show Title, alignment, reveal and visual
choices; queued items, live Output and selected queue position do not change.
Add creates the next item; Update Selected still deliberately edits the selected
item. Empty formatting markers cannot be added as an item without visible text.

Typing `# `, `## ` or `### ` before an existing phrase converts that paragraph
to a heading, keeping its text and inline emphasis. List prefixes work there too.
Typing `# * ` in an empty paragraph switches heading to bullet formatting; the
placeholder can remain until actual content is typed. No words are created or
lost by the formatting markers. Undo/redo preserves the original text.

## Output size and readability

Check Text slides at the smallest output window/card size you intend to use.
Smaller or differently proportioned output areas can wrap text onto more lines.
Fitting is bounded by the configured minimum font size; a crowded slide can
still overflow. Shorten the text, remove unnecessary blank lines, use a larger
card, or split the material into another queued Text item. Reveal fits the whole
slide, including unrevealed points, so its font size remains steady.

Escape numbered markers with a backslash before the number: \1. Point displays
literal 1. Point instead of creating a numbered list. This applies to typing,
pasting, and loading saved source.

## Per-item Content Anchor

Use Default inherits each output’s Text Scene anchor. Explicit Top, Center or
Bottom overrides it on Preview, OBS and Presentation. New Text Scene defaults
are centered; existing saved Scene settings are retained. New editor body
alignment is Center. Clear Contents preserves anchor and all other options.
