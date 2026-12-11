# CRS Controller Test 0.1.0

This is a small operator-control test diagram, not a Biblical atlas or DLC release.
All audience controls are supplied by native CRS Controls; the HTML displays only
the diagram and current live status. No external resources or browser storage.

Media Details sets Controller layout, Starting destination, initial Cities and
Historical period. Save and Bake after choosing defaults. The default layout
combines all four control types. Tree only and Buttons only exercise independent
layouts. Separately identified ZIP variants also default to those two layouts.

The Controller API is version 2. Rebuild the native CRS helper for this patch.
Existing v1 packages keep their normal button API.

Browse Collections / Regions / North or South. Single-click branches to expand,
double-click or Enter to enter a branch. Single-click a stop to select without
changing output, then double-click or Enter to take it. Disabled stops cannot
activate. Controller Back/Home only browse. Overview resets the live diagram.
Toggle Cities; choose Early/Late; unavailable choices stay disabled.

Enable Remember Last View for the preset or queued occurrence to check separate
camera/destination/layer/period state and native browsing position. Different
queue occurrences and Function Buttons stay isolated. No state is stored by the
package across app sessions. Saved authoring defaults are untouched by live use.
