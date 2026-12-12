# Missing Background and Card packages

Missing packages recover independently using the Scene's built-in component
defaults. A missing Background does not replace a valid Card, or vice versa.

| Scene | Background | Card |
| --- | --- | --- |
| Bible | Two Color Gradient | Simple Frame |
| Hymn | Quiet Gradient | Rounded Corner |
| Media | Quiet Gradient | Simple Frame |
| Fixed Presentation | Quiet Gradient | Plain Panel |

Presentation's Follow Scene modes stay enabled and follow the recovered Scene.
The Theme, text, geometry, reading mode and playback position remain unchanged.
Explicit Transparent and None selections remain valid choices. Idle's own
layout and Theme behavior is unchanged.

Resolution covers saved Scene settings, effective queue/Service Plan visuals,
Settings previews and package removal. Queue/Guest source references are not
rewritten by output resolution. A valid same-ID Host package revealed after a
Guest shadow disappears is used before considering a fallback.

The replacement uses its Details-owned visual controls, not incompatible values
from the unavailable package. Single Color defaults to Use Theme, and saved Background Details controls
continue to apply, just as they do for a normal Scene selection.
No library defaults are modified. Imported-image missing-file/Random selection
is separate and retains its existing behavior.

Automated coverage: `test_scene_component_fallback.py`,
`test_background_distribution.py`, `test_scene_package_removal_contract.py`,
and `test_scene_preview_model.py`. The preview golden harness excludes the
later-added gradient phase from historical input and explicitly handles the
new inactive component IDs behind image selections.

Actual-machine acceptance is pending: uninstall a selected Background and Card
separately in Bible/Hymn/Media; compare Preview/OBS/Presentation; check fixed and
Follow Scene Presentation, intentional Transparent/None, saved queue reload,
and unchanged Theme/layout/playback.
