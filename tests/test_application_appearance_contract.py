"""Run with PYTHONPATH=. python tests/test_application_appearance_contract.py."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
from tempfile import TemporaryDirectory
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QWidget, QLabel, QComboBox, QVBoxLayout
from chi_rho_studio.application_appearance import (
    apply_application_appearance, load_application_appearance,
    normalize_application_appearance, save_application_appearance,
)

app = QApplication.instance() or QApplication([])
for invalid in (None, {}, True, "invalid", "Dark", "system"):
    assert normalize_application_appearance(invalid) == "dark"
with TemporaryDirectory() as directory:
    root = Path(directory)
    assert load_application_appearance(root) == "dark"
    for mode in ("light", "dark"):
        save_application_appearance(root, mode)
        assert load_application_appearance(root) == mode
    for payload in ('{"mode": "system"}', '{"mode": "invalid"}', '{}', 'broken'):
        (root / "application_appearance.json").write_text(payload, encoding="utf-8")
        assert load_application_appearance(root) == "dark"
    (root / "application_appearance.json").write_text('{"mode": "system"}', encoding="utf-8")
    assert load_application_appearance(root) == "dark"
    assert '"mode": "dark"' in (root / "application_appearance.json").read_text(encoding="utf-8")
    save_application_appearance(root, "light")
    assert load_application_appearance(root) == "light"

# Match CRS's application stylesheet and controls that existed before switching.
app.setStyleSheet("QComboBox { combobox-popup: 0; }")
widget = QWidget()
layout = QVBoxLayout(widget)
label = QLabel("Existing label")
label.setStyleSheet("font-weight: bold;")
combo = QComboBox()
combo.addItems(["Light", "Dark"])
layout.addWidget(label)
layout.addWidget(combo)
widget.show()
app.processEvents()
output = QWidget()
fixed = QPalette()
fixed.setColor(QPalette.ColorRole.Window, QColor("black"))
output.setPalette(fixed)
app.setStyleSheet("")
app.setStyleSheet("QComboBox { combobox-popup: 0; }")
for mode in ("light", "dark", "light", "dark"):
    apply_application_appearance(app, mode)
    app.processEvents()
    assert output.palette().color(QPalette.ColorRole.Window) == QColor("black")
    assert app.property("crsApplicationAppearance") == mode
    palette = widget.palette()
    background = palette.color(QPalette.ColorRole.Window).lightness()
    text = palette.color(QPalette.ColorRole.WindowText).lightness()
    assert (background > text) == (mode == "light")
    for control in (label, combo):
        assert control.palette().color(QPalette.ColorRole.WindowText) == palette.color(QPalette.ColorRole.WindowText)
        assert control.palette().color(QPalette.ColorRole.Button) == palette.color(QPalette.ColorRole.Button)
    assert "combobox-popup: 0" in app.styleSheet()
source = (Path(__file__).parents[1] / "chi_rho_studio/main_window.py").read_text(encoding="utf-8")
assert 'load_application_appearance(self.data_dir)' in source
assert 'apply_application_appearance(app, "dark")' in source
assert 'apply_application_appearance(app, load_application_appearance(workspace.paths.root))' in source
assert 'if requested == self.parent_window.application_appearance_mode:' in source
assert 'self._select_data(self.application_appearance_combo, "dark")' in source
# The setting lives in its own local file, not the portable settings snapshot.
snapshot = source.split('    def _settings_snapshot(', 1)[1].split('\n    def ', 1)[0]
assert 'application_appearance_mode' not in snapshot
print("Application appearance contract tests passed.")
