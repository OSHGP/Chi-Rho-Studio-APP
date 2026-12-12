from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
renderer = (ROOT / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
main_window = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")

# The image renderer samples the actual on-screen text area, selects a light/dark
# palette, and owns a scrim layer for difficult mixed artwork.
for token in (
    "function sampleImageLuminances",
    "function imageTextCandidateScore",
    "function applyImageAutoContrast",
    'stage.classList.add("image-auto-contrast"',
    'id="imageTextScrim"',
    "--image-auto-scrim-opacity",
):
    assert token in renderer, token

# Background images should only override text contrast when there is no CSS Card
# surface between the image and text.
assert 'backgroundImageSource && String(effective.card_id || "plain_panel") === "none"' in renderer

# Manage belongs to the same image-only visibility block as Image Style/Image.
assert "self.background_library_button.setVisible(background_image_mode)" in main_window
assert "self.card_library_button.setVisible(card_image_mode)" in main_window

print("Scene image contrast contract tests passed.")
