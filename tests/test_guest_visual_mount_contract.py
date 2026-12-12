import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SOURCE = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


guest_open = SOURCE.split(
    "def _open_guest_service_plan_path",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

guest = compact(guest_open)

# Foreign Guest visual packages are extracted only when the operator has not
# selected Ignore Backgrounds and Cards.
assert (
    'ifnotignore_visuals:guest_visuals_root=(guest_root/"visuals")'
    in guest
)
assert "visual_assets_root=guest_visuals_root" in guest

# The extracted visual package is mounted as a temporary lookup layer.
assert (
    'extracted_visuals=(Noneifignore_visualselse'
    'result.get("visual_assets_root"))'
    in guest
)
assert (
    "self.template_manager.set_guest_root(mounted_visuals)"
    in guest
)
assert (
    "self.server.set_guest_components_root(mounted_visuals)"
    in guest
)

# Ignore Backgrounds and Cards strips queue-owned foreign visual selections,
# so Host Scene Appearance/defaults resolve normally.
assert "ifignore_visuals:" in guest
for field in (
    "scene_card_id",
    "scene_card_image_id",
    "scene_background_id",
    "scene_background_image_id",
):
    assert f'"{field}"' in guest

assert "item.pop(field,None)" in guest

# Host state must already be protected before the Guest mount becomes active.
capture = guest.index(
    "self._capture_host_session_for_guest()"
)
template_mount = guest.index(
    "self.template_manager.set_guest_root(mounted_visuals)"
)
server_mount = guest.index(
    "self.server.set_guest_components_root(mounted_visuals)"
)

assert capture < template_mount
assert capture < server_mount

# Guest Close removes the temporary lookup layer before Host settings/content
# are restored.
restore = SOURCE.split(
    "def _restore_host_session_after_guest",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

restore_compact = compact(restore)

assert (
    "self.template_manager.set_guest_root(None)"
    in restore_compact
)
assert (
    "self.server.set_guest_components_root(None)"
    in restore_compact
)
assert (
    restore_compact.index(
        "self.template_manager.set_guest_root(None)"
    )
    < restore_compact.index(
        "self._set_settings(host_settings)"
    )
)

print("Guest temporary visual mount contract tests passed.")
