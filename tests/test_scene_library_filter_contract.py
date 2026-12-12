from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")

assert '"settings.templates.select_all", "Select All"' in source
assert "self._settings_scene_package_select_all_toggled" in source
assert "self._settings_scene_package_type_filter_changed" in source
assert '"background_image", "settings.templates.background_images"' in source
assert '"card_image", "settings.templates.card_images"' in source

# Enabled-only now applies uniformly to packages and images.
assert (
    'if package_type not in {"background_image", "card_image"}:'
    not in source
)
assert 'if not bool(component.get("enabled", True)):' in source
assert (
    "Enable is Random eligibility for every Card/Background visual."
    in source
)

assert 'if enabled_only is not None and enabled_only.isChecked():' in source
assert 'self._refresh_settings_scene_packages(preferred_key=key)' in source

print("Scene library filter contract tests passed.")
