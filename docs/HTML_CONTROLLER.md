# CRS HTML programmable Controller -- version 2

CRS provides native buttons, TreeView, checkboxes and dropdowns. The package
programs their labels, hierarchy, enabled/current values and action meanings.
Media Details continues to prepare/save/bake authored defaults using the
existing scene manifest. Ordinary Controller use changes only the live package.
No map/timeline/genealogy rules, package hotkeys or application-side code are
introduced. Existing version 1 button packages remain supported unchanged.

## Runtime contract

No new manifest fields are required for operator controls. Expose:

```javascript
window.ChiRhoOperatorControls = {
  version: 2,
  getState() { return currentControllerDefinition; },
  activate(id, value) { /* apply the declared live action */ }
};
```

Both methods may return promises; they must complete promptly. getState is a
pure read. Reject until initial CRS scene settings have arrived, so initial
baked settings cannot overwrite a later restore. Validate action IDs and values
inside the package too. CRS invokes only its fixed operation in the canonical
package frame, through the existing private owned-process channel. No caller-
supplied executable expression or arbitrary Qt widget class is accepted.

The state envelope has exactly version (integer 2), title, revision and controls.
controls is an ordered array. Each control has type, globally unique stable id,
plain label and optional enabled boolean (default true).

| Type | Additional fields | Activation |
| --- | --- | --- |
| button | Optional CRS icon ID | activate(control.id), no value |
| tree | nodes array; optional current leaf ID/null | activate(leaf.id), no value |
| checkbox | Required boolean value | activate(control.id, boolean) |
| select | Required options array and value option ID | activate(control.id, option.id) |

A tree node has stable id, plain label, optional enabled boolean and optional
CRS icon ID. A branch has a nonempty children array and has no live action.
A leaf omits children; its ID is its action ID. Branches inherit disabled state
to their descendants. current identifies the live leaf, independently of the
operator's browsed selection. It may be null when the scene is at Overview.

A dropdown option has id, label and optional enabled boolean. Option IDs are
unique within their dropdown. Its current value must identify an option, even
if that option is currently disabled. Disabled options cannot be chosen by an
operator command. Icons apply to buttons and tree nodes only.

Example (also supplied as tests/fixtures/controller_v2.json):

```json
{
  "version": 2,
  "title": "Bible Maps",
  "revision": "map-7",
  "controls": [
    {"type":"button","id":"overview","label":"Overview","icon":"map"},
    {"type":"tree","id":"places","label":"Places","current":"jerusalem",
     "nodes":[{"id":"israel","label":"Israel","children":[
       {"id":"jerusalem","label":"Jerusalem","icon":"pin"}
     ]}]},
    {"type":"checkbox","id":"cities","label":"Cities","value":true},
    {"type":"select","id":"period","label":"Period","value":"early",
     "options":[{"id":"early","label":"Early"},{"id":"late","label":"Late"}]}
  ]
}
```

Return the same stable IDs for the same logical destinations. Change revision
when the available command surface, enabled state or current values change.
A revision change does not rebuild otherwise unchanged Qt controls. After an
action, report the actual resulting state; the package may clamp/reject changes.
CRS never infers the meaning of a selected layer or destination.

## Bounds and validation

Both Python and the fixed native operation validate definitions and typed
commands. Limits are 64 controls, 1,024 total tree nodes, 16 node levels, 128
options per dropdown, and 65,536 UTF-8 bytes for the compact state JSON. V1 keeps
its previous 128-action/16-KiB limits. Labels are nonempty plain strings of at
most 160 characters, without ASCII control characters. IDs/revisions use
1–128 ASCII letters/digits/underscore/dot/colon/hyphen. Control and node IDs are
globally unique within a definition; option IDs are local to each dropdown.
Unknown types/fields, invalid types, duplicate IDs, branch activation, unexpected
values, disabled actions/options and excessive structures are rejected.

CRS-provided icons: map, media, scripture, play, scene, camera, announcements,
person, baptism, choir, piano, standby, ending, transparent, idle and pin.
No package-supplied image paths, SVG markup, URLs or executable callbacks are
accepted as icons. Package strings/labels remain package-owned and localized by
the author; native navigation/feedback uses the CRS locale and layout direction.

## Operator behavior

- Single-click a branch row to expand/collapse it. Double-click or Enter enters
  that branch as the displayed root. Single-click a leaf selects it without
  changing the picture; double-click or Enter sends exactly one activation.
- Arrow/Home/End/Page keys navigate the focused tree using native Qt behavior.
  Backspace goes back one browsed level. Back/Home buttons and breadcrumbs keep
  deep trees within the window. Home browses to the tree root; it never changes
  the picture. An Overview button is an independent package-defined live action.
- The live destination is bold and marked with a dot. Selection/focus retains
  its native visual state, so browsing a different destination does not imply
  that it has become live. Long labels elide; the full label is accessible.
- Buttons activate directly. Space on a focused checkbox toggles it. Dropdown
  interaction sends its stable choice ID, not its translated label. Programmatic
  state refresh never emits commands. Action widgets are disabled while waiting
  for acknowledgement; tree browsing can continue but cannot send another
  command until the pending one settles.
- F1–F12 remain CRS Function Buttons, including while the noneditable Controller
  dropdown has focus. Local tree navigation/Enter and checkbox/dropdown input
  take precedence over conflicting unmodified operator keys. Outside those
  inputs, the existing accepted CRS shortcut behavior remains.

Each tree keeps its own expanded branches, browsed root, selection and scroll
position. With Remember Last View enabled, these native browsing details are
remembered by the existing instance/revision view key. Different queue
occurrences/Function Buttons/Host/Guest/revisions remain separate. With Remember
Last View off, a new take starts browsing at root. Closing/reopening Controls
within the same take retains its current browsing state. Memory is bounded to
256 scopes, is owned by the window and clears when CRS closes.

Package camera/layer/period state still uses ChiRhoViewState capture/restore and
its existing session-only policies. Native browsing is separate from that JSON
and from authored defaults. Restart continues to restart the package's live
scene; it does not act as native tree Home. A new baked revision has a fresh
scope. No ordinary control writes authoring values, presets, artifacts or the
Service Queue anchor. Buttons/values remain bound to source URL, occurrence/take,
helper generation, document token, menu revision and current enabled schema.
Late replies and callbacks from retired widgets cannot target a different take.

## Small test packages

examples/controller-test contains the actual test source. The patch also ships
three independently identified ZIPs: All controls, Tree only and Buttons only.
They are original schematic diagrams, not the Biblical Atlas or DLC publication.
Media Details can also choose any of the three layouts and initial live values.
Import, prepare a named preset and Bake before testing the live Controller.
No audience-facing remote widgets are rendered by the package.

Rebuild the native helper after applying this patch. Old v1 packages need no
package update/Re-Bake. The v2 demonstration requires the new helper. A legacy
helper's version-1 handshake remains supported for version-1 packages; v2
responses are rejected with that handshake. No prebuilt helper is supplied.

Preparation runs smoke, selected Qt/library/queue/Recall/Guest/shortcut tests,
executable actual fixed-native JavaScript tests, actual example-package JavaScript
with DOM stand-ins, raw-string/header syntax and storage/publication contracts.
The full CEF helper is not built here because the SDK is absent. Native build,
CEF rendering, output synchronization/timing, KDE input and native-language
appearance remain actual-machine acceptance.

The earlier layered-button, remembered views, output, target-retention and
Function Button warning passes remain accepted. Test their affected integration
with the new Controller rather than repeating the old feature checklists.

## Subsequent desktop acceptance

The user passed Controller output in Presentation, OBS and Preview, and Remember
Last View for tree and dropdown state. The supplied atlas recording also showed
branch expansion/local selection, prepared action buttons, live map/period
selectors and layer toggles. Preserve these results. Unreported keyboard,
Back/Home/branch entry, alternate layouts and other edge cases remain separate.
When v2 controls become unavailable, CRS hides the tree and clears its focus
so it stops capturing arrow keys during Bible, Hymn or Text output.
Media Details uses a full-width layout for repeatable controls.
