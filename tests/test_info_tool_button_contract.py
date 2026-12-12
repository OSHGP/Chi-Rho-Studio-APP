from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

source = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")

info_button = source.split(
    "class _InfoToolButton(QToolButton):",
    1,
)[1].split(
    "class _InfoGroupBox(QGroupBox):",
    1,
)[0]


# CRS info help is explicitly click-to-show.
assert (
    "self.clicked.connect(self._show_help_tooltip)"
    in info_button
)

# Suppress Qt's normal hover-triggered tooltip.
assert "QEvent.Type.ToolTip" in info_button
assert "return True" in info_button

# Place clicked help beside the info button rather than over it.
assert "self.rect().topRight()" in info_button
assert "QPoint(12, 0)" in info_button

# Associate the tooltip with the button rectangle and give
# click-help a long safety lifetime while the pointer remains there.
assert "self.rect()," in info_button
assert "600000," in info_button

# Moving off the info button dismisses the help immediately.
assert "def leaveEvent(" in info_button
assert "QToolTip.hideText()" in info_button

print("CRS info tool button contract tests passed.")
