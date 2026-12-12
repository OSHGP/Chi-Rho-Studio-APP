# Selective CRS HTML package updates

Settings > Content Libraries > Media > Update HTML Packages opens a ZIP update review. Normal Import Media continues to add an independent copy. Existing Media names remain editable in Details; this change does not create a new duplicate-install requirement.

## Review and selection

The incoming crs-scene.json must declare a stable package_id. This is a source grouping hint, not publisher authentication, signature validation or permission. Package validation and security review still apply. If the field is absent, the update action refuses without modifying a library; ordinary import remains available.

The checklist lists editable local sources associated with that ID and older sources that have no association. Sources declaring another ID are excluded. Linked baked artifacts are not separate candidates. Nothing is checked automatically, and no association is guessed from a filename, title, version or checksum.

Choose the intended copies. For older entries, explicitly confirm that the selected unassociated copies belong to the incoming source. Association is recorded only with a successful update. The same-version package can be reapplied deliberately; this action displays versions but does not impose semantic-version ordering.

Before an update, CRS compares control definitions and effective values. Compatible values are retained, including compatible fields inside repeatable rows. Removed fields, changed types, out-of-range values, invalid/missing selected assets and values affected by new limits are listed. Explicitly accept those resets before continuing. Changing the selected rows clears both consent checkboxes.

## Preserved content

Each selected source keeps its library ID, custom title, linked Bake ID, compatible settings and still-valid managed image/audio references. Selected assets live outside the replaced source folder and remain owned by their original instance. Unselected records/files are unchanged.

The update changes source files, source version/checksum and origin metadata, and creates a fresh exact-byte security review. It never grants approvals based on package identity or another copy's metadata. Existing local exact-checksum approval restoration follows the existing policy.

Existing baked records and output folders are not rewritten, so queued baked output continues using its existing bytes. A changed source checksum makes the existing Bake stale/Needs Re-Bake using the existing status mechanism. Baking remains explicit. Re-Bake, queue/reference behavior and final playback still require actual-machine checks.

## Storage and lifecycle

Extraction, validation, compatibility review and sequential source updates run in a worker. The modal checklist prevents edits through its owning Settings window while review is open. Close is blocked while work is active. The worker releases its action reference, completes before disposal, and the owning Settings action disposes the dialog/session explicitly.

Reviewed index records and source checksums are rechecked before any selected update; if they changed, reopen the review. Each copy stages the reviewed source bytes, validates its checksum, swaps source folders with rollback, then saves the index through its existing atomic temp-file/rename path. A failed index save restores that record in memory and rolls back its source directory. If a later copy fails, prior successful copies remain updated and all results are listed. Failed rollback retains the previous directory and reports its location.

This is handled-failure protection, not a crash-recovery journal or a multi-process installation lock. Do not run concurrent CRS instances against one workspace. No application-wide renderer/transport redesign is included.

Guest-mode package updates are disabled and the Settings action returns before opening the update picker. Service Plan import/adoption semantics are unchanged. The Host/Guest action guard uses production code in stand-in integration tests; full Service Plan travel/output checks remain separate actual-machine work.

## Validation and remaining work

Automated tests cover chosen-copy updates, title/setting preservation, selected image/audio ownership, library reload, unassociated consent, incompatible settings, repeatable rows, cancel, changed snapshots, index-write rollback, partial failure, and an actual baked tree remaining byte-identical while its status becomes stale. Qt offscreen tests cover selection, consent, worker/close lifecycle and literal reports. The Settings action tests execute the production method with stand-ins, including Guest exclusion and preserved table check states. These are not OBS/Presentation or full-app GUI acceptance claims.

The included Announcements trial helper adds only package_id and a test version to the user's existing accepted ZIP. Every other member stays byte-identical. Keep that trial out of Admin publication. Once actual checks pass, add stable IDs in reviewed real package revisions through Admin.

Pending: actual-machine selected-copy/restart/Re-Bake/output checks; Background/Card selector parity and friendly Keep Both; Single Color DLC; release translation review. Source update errors and migration details currently retain diagnostic English alongside localized native labels.
