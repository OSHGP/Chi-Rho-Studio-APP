from pathlib import Path

root = Path(__file__).resolve().parents[1]

requirements = (root / "requirements.txt").read_text(encoding="utf-8")
main_source = (
    root / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")

qr_path = root / "chi_rho_studio" / "church_qr.py"


# ---------------------------------------------------------------------------
# Reusable QR generator
# ---------------------------------------------------------------------------

assert "qrcode>=8.2,<9" in requirements

assert qr_path.exists(), "church_qr.py must provide the reusable QR generator"

qr_source = qr_path.read_text(encoding="utf-8")

assert "from qrcode.image.svg import SvgPathImage" in qr_source
assert "def qr_svg_bytes(" in qr_source
assert "ERROR_CORRECT_M" in qr_source
assert "border=4" in qr_source

# QR output remains derived data. Church Identity stores URL metadata, not
# generated SVG/PNG blobs.
normalize_links = main_source.split(
    "def normalize_church_links(",
    1,
)[1].split(
    "\n\ndef ",
    1,
)[0]

for stored_field in (
    '"id"',
    '"name"',
    '"type"',
    '"url"',
):
    assert stored_field in normalize_links

for forbidden in (
    '"qr"',
    '"qr_svg"',
    '"qr_png"',
    '"qr_code"',
):
    assert forbidden not in normalize_links


# ---------------------------------------------------------------------------
# Qt rendering boundary
# ---------------------------------------------------------------------------

assert "from .church_qr import qr_svg_bytes" in main_source
assert "from PySide6.QtSvg import QSvgRenderer" in main_source

for method in (
    "_church_qr_pixmap",
    "_preview_church_link_qr",
    "_show_church_link_qr_actions",
    "_copy_church_link_qr",
    "_copy_church_link_url",
    "_export_church_link_qr",
):
    assert f"def {method}(" in main_source, method


# ---------------------------------------------------------------------------
# Saved-link QR buttons
# ---------------------------------------------------------------------------

refresh_links = main_source.split(
    "    def _refresh_church_identity_links(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert '"settings.church_identity.preview_qr"' in refresh_links
assert '"settings.church_identity.copy_export_qr"' in refresh_links

assert "_preview_church_link_qr(" in refresh_links
assert "_show_church_link_qr_actions(" in refresh_links

# These controls are now live rather than placeholders.
assert "preview_qr.setEnabled(False)" not in refresh_links
assert "copy_export_qr.setEnabled(False)" not in refresh_links
assert '"settings.church_identity.qr_tools_pending"' not in refresh_links


# ---------------------------------------------------------------------------
# Preview
# ---------------------------------------------------------------------------

preview = main_source.split(
    "    def _preview_church_link_qr(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "QDialog(" in preview
assert "_church_qr_pixmap(" in preview
assert '"settings.church_identity.qr_preview_title"' in preview
assert '"settings.church_identity.copy_qr"' in preview
assert '"settings.church_identity.save_qr"' in preview
assert '"settings.church_identity.copy_url"' in preview


# ---------------------------------------------------------------------------
# Copy / Export
# ---------------------------------------------------------------------------

actions = main_source.split(
    "    def _show_church_link_qr_actions(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "QMenu(" in actions
assert "_copy_church_link_qr" in actions
assert "_export_church_link_qr" in actions
assert "_copy_church_link_url" in actions

copy_qr = main_source.split(
    "    def _copy_church_link_qr(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "QApplication.clipboard()" in copy_qr
assert ".setPixmap(" in copy_qr

copy_url = main_source.split(
    "    def _copy_church_link_url(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "QApplication.clipboard()" in copy_url
assert ".setText(" in copy_url

export_qr = main_source.split(
    "    def _export_church_link_qr(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "QFileDialog.getSaveFileName(" in export_qr
assert "*.png" in export_qr
assert "*.svg" in export_qr
assert "qr_svg_bytes(" in export_qr


# ---------------------------------------------------------------------------
# Runtime QR contract
# ---------------------------------------------------------------------------

from chi_rho_studio.church_qr import qr_svg_bytes

value = "http://localhost:8080"
svg = qr_svg_bytes(value)

assert isinstance(svg, bytes)
assert b"<svg" in svg
assert b"</svg>" in svg
assert len(svg) > 100

# Same URL -> same derived QR artifact.
assert svg == qr_svg_bytes(value)

try:
    qr_svg_bytes("")
except ValueError:
    pass
else:
    raise AssertionError("Empty QR content must be rejected")

print("Church Identity QR tools contract tests passed.")
