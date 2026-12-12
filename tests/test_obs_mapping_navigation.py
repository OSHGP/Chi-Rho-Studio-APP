"""Exercise production OBS navigation methods with real Qt focus/scroll controls."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QScrollArea, QVBoxLayout, QWidget
from chi_rho_studio.i18n import TranslationManager

SOURCE = (Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py').read_text()
TREE = ast.parse(SOURCE)
NAMES = {'_obs_mapping_content_key', '_obs_mapping_page_title', '_open_active_obs_scene_mapping_settings', 'focus_obs_mapping'}
namespace = dict(Qt=Qt, QTimer=QTimer)
for node in ast.walk(TREE):
    if isinstance(node, ast.FunctionDef) and node.name in NAMES:
        node.decorator_list = []
        exec(compile(ast.Module(body=[node], type_ignores=[]), '<production navigation>', 'exec'), namespace)

class NavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_each_output_opens_matching_scene(self):
        for kind, key, title in [('bible','bible','Bible Scene'), ('hymn','hymn','Hymn Scene'), ('media','announcement','Media Scene'), ('announcement','announcement','Media Scene')]:
            calls = []
            owner = SimpleNamespace(state=SimpleNamespace(snapshot=lambda: dict(content_type=kind)),
                i18n=SimpleNamespace(tr=lambda key, fallback: fallback),
                _obs_mapping_content_key=namespace['_obs_mapping_content_key'],
                _open_settings_at=lambda *a, **kw: calls.append((a,kw)))
            owner._obs_mapping_page_title = lambda k: namespace['_obs_mapping_page_title'](owner,k)
            namespace['_open_active_obs_scene_mapping_settings'](owner)
            self.assertEqual(calls, [((None,),dict(section_title=title,obs_mapping_key=key))])

    def test_idle_does_not_navigate(self):
        self.assertEqual(namespace['_obs_mapping_content_key'](dict(content_type='bible',idle=True)), '')
        self.assertEqual(namespace['_obs_mapping_content_key'](dict(content_type='media',transparent_blank=True)), '')

    def make_dialog(self):
        dialog = QDialog(); layout = QVBoxLayout(dialog)
        area = QScrollArea(); area.setWidgetResizable(True); layout.addWidget(area)
        editor = QWidget(); inner = QVBoxLayout(editor)
        spacer = QWidget(); spacer.setMinimumHeight(1200); inner.addWidget(spacer)
        editor.obs_scene_combo = QComboBox(); editor.obs_scene_combo.addItem('Unassigned'); inner.addWidget(editor.obs_scene_combo)
        area.setWidget(editor); dialog.resize(400,250)
        dialog.scene_style_editors = {'announcement':editor}
        dialog._appearance_scroll_areas = {'announcement':area}
        self.addCleanup(dialog.close)
        return dialog, area, editor

    def test_focus_scrolls_to_assignment_without_changing_value(self):
        dialog,area,editor = self.make_dialog(); dialog.show(); self.app.processEvents()
        namespace['focus_obs_mapping'](dialog,'announcement'); self.app.processEvents()
        self.assertGreater(area.verticalScrollBar().value(),0)
        self.assertIs(dialog.focusWidget(),editor.obs_scene_combo)
        self.assertEqual(editor.obs_scene_combo.currentText(),'Unassigned')

    def test_closed_or_unbuilt_page_does_not_receive_focus(self):
        dialog,area,editor = self.make_dialog(); dialog.show(); self.app.processEvents()
        namespace['focus_obs_mapping'](dialog,'announcement'); dialog.hide(); self.app.processEvents()
        self.assertEqual(area.verticalScrollBar().value(),0)
        namespace['focus_obs_mapping'](dialog,'bible'); self.app.processEvents()

    def test_operator_obs_mapping_warning_regression(self):
        project_root = Path(__file__).resolve().parents[1]
        from unittest.mock import Mock
        from PySide6.QtWidgets import QPushButton
        from chi_rho_studio.main_window import MainWindow

        source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
        assert "self.obs_mapping_warning_button = QPushButton(" in source
        assert "active_status_layout.addWidget(self.active_verse_label, 1)" in source
        assert "self.obs_mapping_warning_button.clicked.connect(" in source
        assert "self._open_active_obs_scene_mapping_settings" in source

        app = QApplication.instance() or QApplication([])
        button = QPushButton()
        client = SimpleNamespace(ready=True, scenes=["Valid"])
        state = {"content_type": "bible", "verses": [{"text": "A verse"}]}
        owner = SimpleNamespace(
            obs_mapping_warning_button=button, obs_client=client, obs_enabled=True,
            state=SimpleNamespace(snapshot=lambda: state),
            scene_styles={"bible": {}, "text": {}}, _open_settings_at=Mock(),
            _obs_mapping_content_key=MainWindow._obs_mapping_content_key,
        )
        for method in ("_obs_mapping_page_title", "_obs_mapping_content_name"):
            setattr(owner, method, getattr(MainWindow, method).__get__(owner))
        button.clicked.connect(lambda: MainWindow._open_active_obs_scene_mapping_settings(owner))

        try:
            owner.i18n = TranslationManager(project_root / "locales", "en-US")
            MainWindow._refresh_obs_mapping_warning(owner)
            assert button.isVisible()
            assert button.text() == "OBS: No scene set"
            assert "Click to open Bible Scene" in button.toolTip()
            button.click()
            owner._open_settings_at.assert_called_once_with(
                None, section_title="Bible Scene", obs_mapping_key="bible",
            )

            owner.i18n = TranslationManager(project_root / "locales", "ru-RU")
            state["content_type"] = "text"
            owner.scene_styles["text"]["obs_scene"] = "Missing from OBS"
            MainWindow._refresh_obs_mapping_warning(owner)
            assert button.isVisible()
            assert button.text() == "OBS: Сцена не задана"
            assert "Сцена текста" in button.toolTip()
            owner._open_settings_at.reset_mock()
            button.click()
            owner._open_settings_at.assert_called_once_with(
                None, section_title="Сцена текста", obs_mapping_key="text",
            )

            owner.scene_styles["text"]["obs_scene"] = "Valid"
            MainWindow._refresh_obs_mapping_warning(owner)
            assert button.isHidden()
            owner.scene_styles["text"]["obs_scene"] = ""
            state["idle"] = True
            MainWindow._refresh_obs_mapping_warning(owner)
            assert button.isHidden()
            state["idle"] = False
            client.ready = False
            MainWindow._refresh_obs_mapping_warning(owner)
            assert button.isHidden()
        finally:
            button.close()
            app.processEvents()


if __name__ == '__main__':
    unittest.main()
