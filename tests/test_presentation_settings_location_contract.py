from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")

appearance_start = source.index("    def _appearance_presentation_page(self) -> QWidget:")
appearance_end = source.index("    def _open_background_card_library", appearance_start)
appearance = source[appearance_start:appearance_end]

output_start = source.index("    def _presentation_page(self) -> QWidget:")
output_end = source.index("    def _browser_output_page", output_start)
output = source[output_start:output_end]

# The Presentation appearance editor is owned by Appearance, not Output.
assert "PresentationAppearanceEditor(" in appearance
assert "PresentationAppearanceEditor(" not in output

# Both pages have an explicit unambiguous cross-navigation path.
assert 'settings.presentation.open_output' in appearance
assert 'settings.navigation.output' in appearance
assert 'settings.presentation.open_appearance' in output
assert 'settings.navigation.appearance' in output
assert "def _select_settings_path" in source

# Unsaved Presentation appearance edits drive the shared Appearance Preview.
assert "previewChanged = Signal()" in source
assert "presentation_appearance_editor.previewChanged.connect" in appearance

# Output owns Transparent Blank settings. The stage has a fixed aspect ratio.
assert "presentation_aspect_ratio_combo" not in output
assert "presentation_transparent_blank_mode_combo" in output

print("Presentation settings location contract tests passed.")
