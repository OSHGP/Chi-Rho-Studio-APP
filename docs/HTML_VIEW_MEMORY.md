# Remember Last View

The earlier restore reveal follow-up required rebuilding the native helper.
The subsequent per-instance ownership patch changes Python routing only and
needs no further helper rebuild, package update or Re-Bake. After a successful restore, the helper supplies a framebuffer
sequence and requests a fresh paint. CRS reveals pixels beyond that sequence
as soon as both paint and acknowledgement have arrived, in either order. This
avoids waiting for another change from a static page. The existing bounded
fallback remains for a missing repaint or an older helper. Normal document
loading still occurs on each take; the user passed corrected loading speed in
Preview, Presentation and OBS.

CRS owns the default, queue choice and session memory. A capable package defines
what its view means and how to capture/restore it. The app has no map camera
logic. This addition requires rebuilding the native CEF helper and a package
that implements the capability; older packages continue their normal playback.

## Operator behavior

| Location | Behavior |
| --- | --- |
| Media Details | Save the preset or standalone baked/Guest HTML default. Save/switch/Prev/Next commit it; Close/× discards current unsaved changes. A preference-only edit needs no Re-Bake. |
| Front Media tab | Start from the default. Override the next Show Now or Queue action. After Add, return the front choice to the default for another item. |
| Selected queue entry | Display/edit that occurrence's own boolean and use its own live view memory. Copies of the same preset stay independent. Click its row again to reopen it after Add has reset the front choice. |
| Quick Recall | Use the assigned preset's saved default and that Function Button slot's own session view. Other buttons and queued copies stay independent. No queue entry or front selection is required. |

Changing a checkbox controls future takes and does not move current output.
Enabled takes resume the last remembered live view for that queue occurrence
or Function Button instance and that exact baked revision. Disabled takes start from the baked starting view. A disabled take
does not overwrite the view remembered by earlier enabled takes. New presets
and legacy queue entries default off.

Defaults belong to CRS's named-preset metadata or a standalone baked/Guest
Media record, not package JSON controls or baked HTML bytes. Renaming preserves the preference and view scope. Re-Bake creates
a new prepared revision and a fresh scope; old queued revisions keep their own
scope. Restarting CRS retains defaults and queue choices but clears all captured
views. Session memory is bounded to 256 instance/revision entries of validated
view data.

Queue memory follows the existing stable occurrence ID through edits/reordering.
Adding another copy gives it a fresh ID and Starting View. Each Function Button
slot receives an independent session-only ID, retained across repeated recalls
and button-label changes. Two buttons pointing to the same preset have separate
positions. Moving an assignment to another slot uses that slot's own instance.
Direct unqueued Show Now takes without an existing occurrence start fresh.
Actual media/library/Host-Guest/revision/schema scoping still applies. Function
Button IDs are not added to the service queue or exported with Service Plans.

One checkbox remains. There is no Global/shared-view option, and view positions
are not written to disk. Revisit shared views and cross-session memory only if
operator feedback establishes a need. Presets supply reusable controls/Starting
View and the default boolean; live position belongs to the instance.

Only the one canonical live HTML session captures/restores. Details, Draft,
Enlarge and thumbnail browser exploration are isolated. View memory changes no
saved Starting View, stops, draft controls or bake signatures. The checkbox
appears only for media declaring the supported capability. Guest can override
its queue entries and its own temporary media defaults; it cannot edit Host
preset defaults. Service Plans carry each queued boolean, the baked capability
marker and the reusable media default, without live view snapshots or the Host's
preset collection. Guest Save As carries its temporary default; Guest Close
leaves Host defaults unchanged. Guest cache scopes include its actual library.

For older Service Plans without a carried media default, standalone media starts
off. It can be changed in Guest Media Details. Re-save the source service to carry
its current preset defaults automatically. Changing a default never rewrites
existing queue overrides. See GUEST_MEDIA_VIEW_DEFAULT.md.

## Package contract

Declare the optional capability in root `crs-scene.json`:

```json
"view_state": {"version": 1, "schema": "camera-v1"}
```

The version is integer 1. The schema is a 1–128 character ASCII ID using letters,
digits, underscore, dot, colon or hyphen. The runtime API must match:

```javascript
window.ChiRhoViewState = {
  version: 1,
  schema: "camera-v1",
  capture() { return { position: currentPosition }; },
  restore(view) { setCurrentPosition(view.position); }
};
```

Capture/restore may return promises. They must operate promptly on view state
only, without changing saved controls, audio or package defaults. Capture must
reject until initial baked scene-state delivery has been applied; restoration
must not race a later initial-state reset. The supplied map test implements
that readiness guard. CRS retries initial discovery briefly while holding an
incoming remembered view. Change the schema if the snapshot format changes.

Snapshots are plain JSON objects, at most 12,288 UTF-8 bytes, nesting depth 8
and 512 visited values. Text values are limited to 4,096 characters; keys to
128. Control characters, non-finite numbers, cycles, functions and prototype
keys are rejected. Packages must also validate their own semantic values.
Only the package interprets coordinates, page positions or other view content.

The native bridge accepts fixed `view-state`/`view-restore` JSON commands only
for its package-only main frame. Requests are bound to source URL, request ID,
document generation and schema; restore additionally requires the exact current
document token. The fixed operation calls this API and returns validated JSON.
No remote debugging port or caller-supplied executable expression is exposed.
Views travel only over the private owned-process channel and are not logged.

## Handoff and verification

Periodic capture preserves a recent good snapshot. On departure a final read
waits at most 150 ms without blocking the GUI thread. On return, discovery waits
for the incoming usable frame and its initial package state. Incoming frames
and local HTML program audio remain withheld while restoration settles. Reveal
follows an acknowledgement and fresh frame, with bounded fallback. The app gives
up restoration within one second after incoming readiness; it cannot undo an
authored restore implementation that itself applies changes late. Authors must
keep restore prompt. Old requests, replies and document callbacks are retired.

The delivery includes Map Test 0.9.0 with the same `oshgp.maps.test` package ID.
Use the reviewed Media package-update flow, then Re-Bake the presets to publish
the new capability marker. Its pointer/authoring/operator behavior is retained.
It is an English test package, not a full Bible map or a DLC publication.

Preparation runs smoke, 194 focused Python tests, four existing source contracts,
executable bridge/map JavaScript checks and C++ bridge-header syntax validation.
The 39 new Python tests exercise real storage, Qt editors, production Settings/
queue/Recall/render methods, Guest plan round trips, private parser handling,
scope isolation, reload, readiness, timeouts, frame reveal and session cleanup.
English/Russian widgets were rendered and inspected. The full native helper was
not compiled here because the CEF SDK is absent; native build, rendering/audio,
timing, platform and native-language acceptance remain desktop checks.

## Current acceptance and ownership follow-up

The user passed preset restart persistence, saved defaults, per-queue checkbox
choices, F4 recall/session reset, Details/Enlarge versus live-view isolation,
corrected Preview/Presentation/OBS loading speed and Controls-window shortcuts.
The user subsequently passed independent stored views for repeated queued
Main View/Another Guy occurrences and staggered Hymn/map playback. Preserve
these passes. The ownership follow-up adds 11 executable regressions; its
verifier runs smoke,
229 focused tests, bridge JS/header syntax and four source contracts. No native
helper changes are included.

The accepted independent-view test used repeated copies of the same presets,
followed by alternating Hymns and maps. Unreported reorder/new-copy and other
edge cases stay separate. The next package test adds menu-path/selection data
alongside the camera; see HTML_OPERATOR_HIERARCHY.md. Existing passes remain
accepted and do not need another full test round.
