from pathlib import Path

source = (
    Path(__file__).resolve().parents[1]
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")

assert "applicationStateChanged.connect(" in source
assert "self._recover_modal_dialog_after_activation" in source
assert "def _recover_modal_dialog_after_activation(" in source
assert "Qt.ApplicationState.ApplicationActive" in source
assert "QTimer.singleShot(0, self._raise_active_modal_dialog)" in source
assert "def _raise_active_modal_dialog(" in source
assert "QApplication.activeModalWidget()" in source
assert "modal.raise_()" in source
assert "modal.activateWindow()" in source
assert "handle.requestActivate()" in source

print("Modal recovery contract tests passed.")
