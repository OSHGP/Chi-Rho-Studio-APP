# Chi Rho Studio Workspaces

Chi Rho Studio is portable-first. Unless the user chooses another location, all user-owned content is stored in `workspace/` beside the application.

## Default layout

```text
ChiRhoStudio/
├── ChiRhoStudio.exe          # packaged Windows build, when available
├── _internal/                # packaged runtime files
├── workspace/
│   ├── workspace.json
│   ├── session.json
│   ├── bibles/
│   │   ├── bibles.sqlite
│   │   └── ebible_catalog.json
│   ├── hymns/
│   │   └── hymns.sqlite
│   ├── service_plans/
│   ├── component_packages/
│   │   └── installed/
│   │       ├── backgrounds/
│   │       ├── cards/
│   │       └── layouts/
│   ├── themes/
│   ├── media/
│   │   ├── media_library.json
│   │   └── items/
│   └── imports/
└── workspace-location.json   # only when a custom location is selected
```

Source runs use the same rule: `<repository>/workspace/`.

## First launch

The application creates an empty default workspace. It does not preload a queue, Bible translation, hymn, Media item, or demonstration database. The empty Media index is created when the application opens the Media library. It does not search operating-system application-data folders or earlier prototype paths.

## Scene-package migration

When a pre-0.14.14 workspace is opened, packages under `templates/backgrounds`, `templates/cards`, and `templates/layouts` are moved to `component_packages/installed`. Existing destinations are never overwritten; unresolved conflicts remain in the legacy folder for manual review.

## Changing location

Open **Settings → General → Workspace** and choose one action:

- **Use existing workspace** requires a valid `workspace.json`.
- **Copy current workspace here** creates a verified copy and leaves the source unchanged.
- **Move current workspace here** activates a verified copy and removes the old folder after the restarted application successfully opens the new one.
- **Create a new empty workspace here** requires an empty folder.

A custom location is recorded in `workspace-location.json` beside the application. Returning to the default adjacent workspace removes that file.

## Safe copying

Before a copy or move, Chi Rho Studio checkpoints SQLite write-ahead logs. SQLite databases are copied with SQLite's backup operation. Other files are copied to a temporary staging directory. The destination is activated only after its `workspace.json` validates successfully.

## Removable drives

A workspace may live on a USB drive. Close Chi Rho Studio before disconnecting it. When a selected workspace is missing or read-only at startup, the application offers:

- Retry
- Locate Workspace
- Use Default Workspace
- Exit

It does not create a replacement folder at the missing custom path and does not silently fall back to a hidden user-data location.

## Updates

Application updates must replace application files while preserving:

```text
workspace/
workspace-location.json
```

Fresh release archives must not contain `workspace/`, `session.json`, `bibles.sqlite`, `hymns.sqlite`, or a user Media library.

## Service Plans

Named `.chirho` files normally save under `workspace/service_plans/`. Recent and active plan paths inside the workspace are stored relative to the workspace root, so moving or copying the complete workspace preserves those references.

A Service Plan may also be opened or saved outside the workspace. Those explicit external paths remain absolute and are not copied automatically during a workspace move. The queue is still auto-restored through `session.json`, but that session copy is separate from the named `.chirho` file.

Portable `.chirho` packages may embed managed Media assets. Opening one imports missing embedded Media into the active workspace's normal `media/items/` structure. It does not create a second package system or write Media beside the application executable.
