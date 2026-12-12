# Suggested HTML package names

CRS HTML packages may declare an optional import-name hint in the existing
root `crs-scene.json`:

```json
{
  "schema": "chi-rho-studio.scene",
  "version": 1,
  "package_id": "org.example.bible-maps",
  "package_version": "1.0.0",
  "suggested_name": "Bible Maps",
  "uses": [],
  "controls": []
}
```

`suggested_name` is a trimmed, Unicode-normalized, nonempty string of at most
120 characters without control characters. It is literal author content, not a
translation key, filesystem path, package ID or preset name. It is optional;
older packages remain supported. Invalid values receive a localized diagnostic
through the existing package-message path.

## Import behavior

- Single HTML ZIP import: prefill **Name** with the suggestion when supplied.
  Otherwise start empty with the **Package name** placeholder. Show the note
  “Give this package a short name you’ll recognize in the Media Library and
  queue.” Import becomes available once a nonblank name is entered.
- Batch import: use each valid suggestion. A package without a suggestion gets
  a localized numbered fallback, such as Package 1 or Пакет 1, avoiding names
  already in use or successfully imported during that batch.
- Explicit user names always take precedence. An installed package update keeps
  the user's existing name even if the incoming suggestion changes.
- Image/video imports retain their filename-derived initial names and do not
  show the package naming note.
- Programmatic imports retain their legacy filename/folder fallback when neither
  an explicit name nor a suggestion is supplied. The single-import empty field
  is a UI policy, not a breaking change to the library API.

The importer reads a bounded hint from the ZIP without extracting it. It honors
the same conventional wrapper-folder layout and ignores macOS metadata. A hint
does not approve a package: full existing archive, manifest and resource checks
still govern installation. Unreadable/oversized hint metadata leaves the UI name
empty; the actual import validator remains authoritative.

Package Name and the **Presets** selector stay separate. For example, a package
named Announcements with a preset named Sunday produces `[HTML] Announcements-Sunday`.
The source entry filename and package version remain independently available in Details.
This update does not automatically rename existing installed items or change
existing queued references. Existing packages can be renamed through Details.

New content should be prepared and published through the established DLC/Admin
workflow. This app update adds support for the metadata; it does not republish
or rewrite installed or remote package ZIPs.
