# CRS HTML operator controls

CRS 0.15.1jp -- 2026-10-30

## Operator workflow

The Main Window Navigation section contains Previous, Next and Controls. Controls
stays enabled so the operator can open the window before supported content is live.
Its collapsed-sidebar proxy opens the same window. Library selection, queue
highlighting and Media Details do not retarget it.

Open Controls and click a package-named button. The modeless native window stays
outside the shared CEF picture; Presentation and OBS show the resulting scene
without this operator interface. The package owns names, navigation and current
selection. CRS owns presentation, validation, routing and feedback. Closing or
reopening Controls does not reload the HTML scene. Unsupported content clears
its package action buttons and shows the existing localized message:
"No operator controls for the active content." The Main Window entry remains
enabled. An open window follows the live scene, showing or clearing its actions
as supported content appears or disappears.

No package number/function-key shortcuts are registered. Idea 2 was explicitly
abandoned. Normal native widget accessibility remains. Existing Previous/Next,
Function Buttons, Media Details capture, Save/Bake and authored audience-visible
HTML controls retain their behavior. Live actions do not change saved controls.

## Package opt-in and live menu

First version uses an explicit **versioned runtime API**, not a guessed package
name, a Maps-specific manifest field or a parsed list of coordinates. This also
lets the active baked document describe its actual prepared content. Existing
manifest formats are unchanged.

```javascript
window.ChiRhoOperatorControls = {
  version: 1,
  getState() {
    return {
      version: 1,
      title: "The Exodus Journey",
      revision: "menu-1",
      items: [
        {id: "overview", label: "Overview"},
        {id: "sinai", label: "Mount Sinai", enabled: true}
      ],
      current: "overview"
    };
  },
  activate(id) {
    // Validate id, update this package's live scene, then return/resolve.
    // CRS subsequently reads getState() for confirmation/current selection.
  }
};
```

Both methods may return promises. getState must describe state without advancing
playback or changing the view. Change revision whenever the available actions or
the meaning of an ID changes. IDs/revisions use 1-128 ASCII letters, digits,
underscores, periods, colons or hyphens. Titles/labels use 1-160 printable Unicode
characters. Labels are package-owned language and literal text. The UI accepts
1-128 uniquely named actions with optional Boolean enabled; current is an action
ID or null for free exploration. Menus are bounded to 16 KiB. Keyboard-binding
fields, arbitrary Qt widgets and executable command strings are not accepted.

The list is obtained from the live document, so a baked journey's captured stops
supply its names/views. Source authoring arrays are not consulted by CRS during
navigation. Re-bake and take the new bake to publish edited prepared data.

## Shared command bridge

A controller queries only the existing canonical package-only CEF session. It
never creates another map renderer. Probe frequency is roughly twice per second
for supported menus and once every two seconds for unsupported pages. Queries do
not advance OutputState revisions or reload the page.

The native helper exposes bounded private operator-state and operator-action
messages. It checks the exact encoded source URL and document generation before
running one fixed JavaScript operation. That operation checks API version, menu
revision, action ID and enabled state, invokes activate once, then returns the
new state. Package/operator text is JSON data, not interpolated executable code.

CRS binds requests to live source, content revision, CEF process generation,
document generation, menu revision and request ID. Switching content, retaking or
re-baking/reloading the same URL, process restart and shutdown invalidate old
requests and window callbacks. Pending commands disable action buttons. Replies
expire after five seconds; commands are not automatically replayed. Failed or
unconfirmed actions clear the menu until a fresh handshake. Output frames continue
through the existing shared Preview/Presentation/OBS path.

CefCustomHtmlSession recognizes an explicit OPERATOR_BRIDGE 1 banner. An older
helper does not silently accept commands; the Controls window opens with no
package actions until the helper is rebuilt. Package confinement, audio routing and rendering remain intact.

## Rebuild and acceptance

The update includes rebuild_helper.py. It rebuilds the existing configured CMake
helper target with two build jobs, validates the resulting ELF bridge markers,
backs up the old staged executable and atomically replaces that executable only.
A failed build leaves the staged helper intact. It does not run the full clean
build script or delete the CEF SDK, build directory, libraries or resources.
A configured CEF build/SDK is required on the user's machine.

Preparation here has no CEF SDK/runtime. Real Qt/controller tests, actual bridge
JavaScript, map behavior, smoke tests and installer checks run here. Native helper
compilation and live output checks use the user's machine; reported acceptance is
recorded below. Source-only verification is explicitly identified and is not
native acceptance.

Use Map test v0.8.0: install, capture two stops, set Journey Name, Bake Scene and
show the bake as live content. Check Controls appears below Next, buttons match
the journey, stop/Overview actions update Preview/Presentation/OBS together, and
neither audience output contains the native menu. Check switching away, retaking,
re-baking/reloading, closing/reopening, pending commands, helper restart, long
labels, English/Russian generic feedback and unchanged saved stops/audio.
Native Review, full biblical maps and multiple named bakes remain separate work.

## Actual-machine checkpoint -- 2026-10-30

The user passed Controls, locale translation, Enlarge, Capture View and the HTML
Media Quick Recall correction. Screenshots show the Map Journey action list and
the empty-content message. The subsequent always-available Main Window entry is
covered by focused Qt tests; its actual-machine UI check remains pending. Retain
unexercised stale-request/reload/helper-restart and saved-data/audio edge checks
in TODO, separately from Native Review and platform-wide coverage.
