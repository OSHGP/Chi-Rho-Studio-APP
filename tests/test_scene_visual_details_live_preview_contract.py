import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def class_source(name: str) -> str:
    tree = ast.parse(SOURCE)

    node = next(
        item
        for item in tree.body
        if isinstance(item, ast.ClassDef)
        and item.name == name
    )

    lines = SOURCE.splitlines()

    return "\n".join(
        lines[node.lineno - 1 : node.end_lineno]
    )


appearance = class_source("AppearancePreviewPanel")
details = class_source("ScenePackageDetailsDialog")
settings = class_source("SettingsDialog")


assert "compact: bool = False" in appearance
assert "if self._compact:" in appearance

# Details reuses Appearance's preview widget/lifecycle.
assert "AppearancePreviewPanel(" in details
assert "compact=True" in details
assert "panel.schedule_update()" in details
assert "panel.shutdown()" in details

# Details itself must not own a second preview channel/CEF implementation.
assert "create_settings_preview_channel" not in details
assert "create_settings_preview_host" not in details
assert "set_settings_preview_state" not in details

for key in (
    '"background_animate"',
    '"background_reduced_motion"',
    '"background_intensity"',
    '"background_motion_mode"',
    '"background_motion_direction"',
    '"background_motion_angle"',
    '"background_motion_speed"',
    '"background_motion_travel"',
):
    assert key in settings

assert '"card_id"' in settings
assert "preview_state_provider=details_preview_state" in settings

print(
    "Chi Rho Studio Visual Details shared live preview "
    "contract passed."
)
