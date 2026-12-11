# Workspaces and Service Plans

[Contents](README.md)

## Keep your workspace safe

By default, user content lives in `workspace` beside the application. Use
**Settings > General > Workspace** to change it.

- **Use existing workspace** opens a folder with a valid `workspace.json`.
- **Copy current workspace here** makes a copy and leaves the original.
- **Move current workspace here** switches to the copied location and
  removes the old folder after the new workspace opens successfully.
- **Create a new empty workspace here** starts with an empty folder.

Keep a separate backup. Close every CRS instance before manually copying a
workspace or disconnecting its drive. For an application update, retain the
workspace, `workspace-location.json` if you chose a custom location, and
application preferences in `application-settings.json`. Back up installed
language files when carrying them to a new application folder.

## Save and open a plan

- **File > Save Service Plan** saves the named `.chirho` plan. Use
  **File > Save Service Plan As…** to keep a distinct copy. A star in the
  window title shows unsaved changes. The remembered startup queue is
  separate from the saved plan.
- **File > Open Service Plan…** loads a plan. A slower interactive Open can
  show **Opening Service Plan** progress. Wait for it to finish and read any
  resource warnings. Opening a plan can take its first playable item live.
- **File > New > Service Plan** uses the configured **Service Plan Template**
  as a fresh, unsaved service. **Template > Edit…** edits the template
  directly and **Template > Close** exits the editor.

For a plan from another workspace, choose **Guest** for temporary resources
and a return to the Host session via **Guest > Close**. Choose
**Open as Local Service** to adopt the service into the receiving workspace.
**Scripture Only** brings in Bible passages. **Full Service** brings in the
service queue and available packaged resources. Review whether the selected
mode will add passages or replace the queue. Review the resulting appearance
and warnings before going live.

Plans can carry queue items, notes and supported packaged resources. Keep
a full workspace backup for application data and content outside the plan.
Rehearse the opened copy on the receiving computer, especially Media and
the intended Bible editions.

Related topics: [Service Queue](SERVICE_QUEUE.md) and
[Troubleshooting](TROUBLESHOOTING.md).

[Online Wiki](https://github.com/OSHGP/Chi-Rho-Studio-APP/wiki) for worked
examples of Guest services, Local adoption and templates.
