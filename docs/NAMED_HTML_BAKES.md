# CRS HTML presets and baked versions

Each installed CRS HTML package keeps one Media Library row. Media Details has
an editable **Presets** dropdown and **Remove** beneath it. The front Media
tab has the package heading and a selection-only dropdown above Output Visuals.

## Draft and publication flow

| Action | Behavior |
| --- | --- |
| Save | Stores the selected preset's name and draft settings without publishing. Retains the existing Save-and-close behavior. |
| Select another preset | Saves the outgoing preset's rename/settings, then loads the selected preset. |
| Edit an existing preset's name | Renames that same preset on Save, Bake or navigation. Keeps its stable ID and current baked version. Typing/focus loss alone does not save. |
| Select blank, then enter a name | Creates a separate preset from package defaults on Save, Bake or navigation. |
| Close / × | Discards the current unsaved editor changes. Earlier explicit saves and name switches remain saved. |
| Bake / Re-Bake | Creates or updates the selected name's published artifact from its saved draft. |
| Remove | Confirms the selected name, removes its saved draft, and reclaims its unused published revisions. |

Names are trimmed, Unicode-normalized and limited to 120 characters without
control characters. Names must be unique within the package, ignoring case.
Typing another preset's name shows a validation message; it never merges or
overwrites that preset. Choose its dropdown row to switch to it instead.
Names are user content; changing the interface language does not translate
them. The generated initial View 1 label is localized at adoption.

Renaming alone does not require Re-Bake. The prepared HTML, bake signature and
revision ID remain intact. Current baked display metadata is saved atomically
with the preset's name; future front/Function Button takes use the new name.
Already queued occurrences retain their reference labels and prepared revisions.
Changing settings still requires an explicit Bake/Re-Bake as before.

Existing single-bake scenes are adopted lazily on first editable Details opening:
their saved draft and existing artifact become the first named entry without
rewriting package/artifact bytes or old queue references. Removing the last name
leaves the installed package available for new authoring.

## Blank package-default choice in Details

The first row in the editable Details dropdown is blank. Its tooltip and
accessible name are **New preset (package defaults)**. Selecting it saves the outgoing named
draft, then loads the defaults declared by the installed package's manifest.
It does not overwrite a saved name or select an unnamed playback item.

This is a transient starting point: enter a unique preset name before Save or
Bake to create a separate version. Close discards template edits. Selecting an existing
name or using Prev/Next from the still-unnamed template leaves template controls
unsaved; surrounding package metadata/security follows the existing navigation
save path. Remove is unavailable for the blank row. Failed outgoing saves keep
the current named editor and its changes in place.

The blank row is **only in Media Details**, never the front Media dropdown. It
does not create a blank named record or an artifact, and it does not alter live
output or the front selector's remembered choice.

## Playback and portability

The front dropdown chooses the next Show Now or Queue action. Changing it does
not take output. It remembers each package's selection while CRS remains open.
Draft-only names show the warning but cannot be taken until first baked. A stale
name continues using its previous successful bake.

Queue references use `[HTML] Package Name-Preset Name` through the existing queue
label formatter. Each successful named bake publishes a new immutable artifact
revision. Existing queued/live copies retain their prepared revision through
re-baking and name removal. Editing an old queued occurrence remains bound to
that exact revision; selecting another reusable name explicitly returns the
front editor to normal new-occurrence mode.

Function Buttons offer stable named targets. Their future takes follow that
name's latest successful artifact, independently of the front dropdown. Removing
the name makes its Function Button target unavailable. Existing pre-upgrade
artifact assignments remain associated with their adopted name.

Service Plans carry only the required prepared HTML and assets, using the
existing ordinary-HTML delivery. They do not carry the author's named draft
collection or machine settings. Each carried scene includes its reusable
Remember Last View default separately from queue overrides; live positions and
Function Button assignments are not exported. Guest cannot mutate Host-owned
drafts. See GUEST_MEDIA_VIEW_DEFAULT.md.
Package updates migrate every named draft through the existing compatibility
review and reset-consent flow. Failed publication preserves the usable artifact.

Removing a name reclaims unreferenced artifact files after the index commit.
Revisions still required by the current queue/live output remain private local
dependencies. Whole-package removal continues using the existing detached-Media
ownership/reclamation system, extended to validate the complete revision group.

Removal preserves all other names' drafts, prepared revisions and bake status.
An initial View 1 without an adopted legacy bake must never claim another name's
first revision. Legacy cleanup requires the artifact to lack the named ownership
marker, in addition to its existing source-owned legacy membership checks.

If the earlier removal bug already deleted a different name's prepared file,
Re-Bake that affected name once from its saved draft after applying the fix.
The patch prevents future incorrect cleanup; it cannot restore previously
deleted artifact bytes or the exact missing revision of an old queued item.

## Re-bake indicators

The oven appears beside every affected dropdown item and beside the selected
field. The Media Library package row warns when any named draft needs baking or
re-baking. Classification remains on the existing worker with private snapshots,
per-name Themes, generation guards and no live-library mutation. Pending editor
changes mark only the current editor; Close discards them. Failed/unreadable
checks are never treated as Current.

## Storage and compatibility

The editable source owns `crs_named_bakes` (stable IDs, names, draft values and
current artifact IDs), its selected ID and complete owned revision-ID list.
Its existing `crs_scene_values` and `crs_scene_baked_media_id` reflect the selected
draft for compatibility with the established bake/preview pipeline. Artifacts
remain ordinary baked HTML. Names do not become filesystem paths.

The original preset authoring pass preserved native sources and the previously
accepted icons. The subsequent **Remember Last View** extension adds the generic
native capture/restore bridge and requires a helper rebuild. Its preset default
and per-queued-item override are separate from the front selector's remembered
name. See [HTML_VIEW_MEMORY.md](HTML_VIEW_MEMORY.md) for capability, session
memory, package update and desktop acceptance details.

## Verification

The delivery verifier runs the existing smoke suite, focused named-bake,
navigation, worker, indicator, updater, Guest, Quick Recall, operator and icon
tests, and the legacy publication/status/logical-storage assertions. New tests
use real managed packages, actual artifact publication, real Service Plan
export/import and real offscreen Qt editor/selector widgets. Native rendering
services are not launched. Actual-machine output/appearance acceptance and
native-language review remain separate.

The user subsequently passed preset checks 1–9: labels/blank placement, creation,
rename without re-baking, automatic saves, Close/× discard, duplicate protection,
independent bake indicators, removal isolation and queue/Preview/Presentation/OBS
behavior. The existing duplicate-name warning is acceptable. The Function Button
rename check and the restart portion of check 10 also passed.
Unreported legacy-adoption, final-preset removal, package-update, Service Plan/
Guest and native-language cases remain separate. The reported HTML-to-HTML
Controls delay is tracked independently from these accepted preset checks.

Smooth HTML-to-HTML Controls switching and Guest baked-scene loading as temporary
HTML items also passed. Remember Last View default/queue/Quick Recall/restart,
Details-preview isolation and loading speeds subsequently passed. Its new
per-instance ownership subsequently passed for repeated queued views and
staggered Hymn/map playback; see HTML_VIEW_MEMORY.md. Unreported edges remain
separate from those accepted checks.

## Function Button targets across Re-Bake

Function Buttons select the stable package/preset identity, resolving its newest
baked artifact when recalled. Settings refresh must use that same identity,
including after Bake, rename or unrelated Media changes. Older raw-artifact
bindings are normalized through the existing resolver. A missing target remains
Unavailable preset until explicitly reassigned; deleting and recreating the
same name creates a different preset identity.

A refresh previously rebuilt the target list with artifact IDs and could fall
back to Opening Passage. The repair prevents future target loss. If the old
refresh already cleared a saved assignment, reselect its preset once. The app
cannot infer an erased assignment. Existing queued artifacts remain unchanged;
a new bake receives a fresh runtime view-memory scope.

Automated regression checks cover repeated Bake, real F4 dispatch, serialized
binding/reload, legacy IDs, independent presets, rename, deletion/recreation,
ordinary media, signal blocking and retained queue bytes. On the desktop,
Re-Bake the assigned preset twice, confirm F4 still targets its current bake,
and reopen Settings to confirm the assignment. No helper rebuild is needed.
