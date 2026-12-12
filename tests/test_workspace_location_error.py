import errno
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QMessageBox, QTextEdit, QWidget

from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.qt_translations import install_qt_translations
from chi_rho_studio.server import OutputServerBindError


class WorkspaceLocationErrorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.addCleanup(install_qt_translations, self.app, "en-US")
        self.window = QWidget()
        self.addCleanup(self.window.close)
        self.window.workspace = Mock(root=Path("source"))
        self.window.server = Mock(port=8765)
        self.window.presentation_windows = []
        self.window._save_session = Mock()
        self.window._restart_application = Mock()
        self.locale_path = Path(__file__).resolve().parents[1] / "locales"
        self.target = Path("target")

    def show_copy_error(self, mode, failure):
        self.window.workspace.copy_to.side_effect = failure
        MainWindow._apply_workspace_change(self.window, mode, self.target)
        self.window.workspace.copy_to.assert_called_once_with(self.target)
        self.window.workspace.activate.assert_not_called()
        self.window.server.stop.assert_called_once()
        self.window.server.start.assert_called_once()
        self.window._restart_application.assert_not_called()
        self.assertIsNone(QApplication.overrideCursor())

    def check_details(self, locale, expected_title, expected_summary, expected_toggle):
        self.window.i18n = TranslationManager(self.locale_path, locale)
        install_qt_translations(self.app, locale)
        diagnostic = "\n".join(f"[Errno 2] /tmp/<folder>/file-{i} & ошибка" for i in range(80))
        clipboard = self.app.clipboard()
        self.addCleanup(clipboard.setText, clipboard.text())
        inspected = Mock()

        def inspect_dialog(dialog):
            inspected()
            dialog.show()
            try:
                self.app.processEvents()
                self.assertEqual(dialog.icon(), QMessageBox.Icon.Critical)
                self.assertEqual(dialog.windowTitle(), expected_title)
                self.assertEqual(dialog.text(), expected_summary)
                self.assertEqual(dialog.detailedText(), diagnostic)
                details = dialog.findChild(QTextEdit)
                self.assertIsNotNone(details)
                self.assertFalse(details.isVisible())
                toggle, = [button for button in dialog.buttons()
                           if dialog.standardButton(button) == QMessageBox.StandardButton.NoButton]
                self.assertEqual(toggle.text().replace("&", "").rstrip(".…"), expected_toggle)
                toggle.click()
                self.app.processEvents()
                self.assertTrue(details.isVisible())
                self.assertTrue(details.isReadOnly())
                self.assertGreater(details.verticalScrollBar().maximum(), 0)
                self.assertEqual(details.toPlainText(), diagnostic)
                details.selectAll()
                self.assertTrue(details.textCursor().hasSelection())
                details.copy()
                self.assertEqual(clipboard.text(), diagnostic)
            finally:
                dialog.close()

        with patch.object(QMessageBox, "exec", new=inspect_dialog):
            with patch.object(QMessageBox, "critical", side_effect=AssertionError("Expected a details dialog")):
                self.show_copy_error("copy", OSError(diagnostic))
        inspected.assert_called_once()

    def test_english_details(self):
        self.check_details(
            "en-US",
            "Workspace Location",
            "Chi Rho Studio could not change the workspace. The current workspace was left unchanged.",
            "Show Details",
        )

    def test_russian_details(self):
        self.check_details(
            "ru-RU",
            "Расположение рабочей области",
            "Chi Rho Studio не удалось изменить рабочую область. Текущая рабочая область не была изменена.",
            "Показать подробности",
        )

    def test_move_failure_still_reports_output_server_recovery_failure(self):
        self.window.i18n = TranslationManager(self.locale_path, "en-US")
        port = self.window.server.port
        recovery_error = OutputServerBindError(port, port, OSError(errno.EADDRINUSE, "Busy"))
        self.window.server.start.side_effect = recovery_error
        with patch.object(QMessageBox, "critical") as critical:
            with patch.object(QMessageBox, "exec", autospec=True) as execute:
                self.show_copy_error("move", OSError("Copy failed"))

        critical.assert_called_once()
        _, title, text = critical.call_args.args
        self.assertEqual(title, "Output Server Port")
        self.assertIn(str(recovery_error), text)
        execute.assert_called_once()


if __name__ == "__main__":
    unittest.main()
