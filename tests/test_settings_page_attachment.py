"""Exercise production Settings methods without importing the application.

Qt tests use real widgets when PySide6 is available. Lifecycle tests also run
in environments without Qt; neither substitutes for playback verification.
"""
import ast
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'
TREE = ast.parse(SOURCE.read_text(encoding='utf-8'))
SETTINGS = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == 'SettingsDialog')


def methods(names, namespace):
    nodes = [n for n in SETTINGS.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(nodes) == len(names)
    module = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), *nodes], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), str(SOURCE), 'exec'), namespace)
    return {name: namespace[name] for name in names}


class Timer:
    callbacks = []

    @classmethod
    def singleShot(cls, delay, callback):
        cls.callbacks.append(callback)


class Area:
    def __init__(self):
        self.content = None
        self.attachments = 0

    def setWidget(self, content):
        self.content = content
        self.attachments += 1

    def widget(self):
        return self.content

    def verticalScrollBar(self):
        return SimpleNamespace(value=lambda: 0)


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        Timer.callbacks = []
        namespace = {'QTimer': Timer, 'QScrollArea': Area}
        self.harness = type('Harness', (), methods({
            '_load_current_settings_page', '_attach_settings_page_content',
            'navigation_state',
        }, namespace))()
        h = self.harness
        self.page = SimpleNamespace()
        h.isVisible = lambda: True
        h.settings_stack = SimpleNamespace(currentIndex=lambda: 3, widget=lambda index: self.page)
        h._settings_autosave_ready = True
        h._settings_scroll_areas = {}
        h._scene_packages_stack_index = 4
        h._scene_packages_initial_load_pending = True
        h._settings_displayed_item = None
        h._appearance_tree_item_to_page = {}
        self.refreshes = []
        self.restores = []
        def refresh():
            self.refreshes.append(True)
            h._scene_packages_initial_load_pending = False
        h._refresh_settings_scene_packages = refresh
        h._restore_loaded_settings_scroll_positions = self.restores.append

    def pending_page(self):
        shown = []
        self.page._settings_pending_content = SimpleNamespace(show=lambda: shown.append(True))
        self.page._settings_scroll_area = Area()
        return shown

    def test_hidden_dialog_does_not_attach_or_populate(self):
        self.pending_page()
        self.harness.isVisible = lambda: False
        self.harness._scene_packages_stack_index = 3
        self.harness._load_current_settings_page()
        self.assertEqual(self.page._settings_scroll_area.attachments, 0)
        self.assertEqual(self.refreshes, [])
        self.assertEqual(Timer.callbacks, [])

    def test_first_visit_attaches_once_and_restores_once(self):
        shown = self.pending_page()
        for _ in range(2):
            self.harness._load_current_settings_page()
        self.assertEqual(self.page._settings_scroll_area.attachments, 1)
        self.assertEqual(shown, [True])
        self.assertEqual(len(Timer.callbacks), 1)
        Timer.callbacks.pop()()
        self.assertEqual(self.restores, [3])
        self.assertEqual(self.refreshes, [])

    def test_restored_background_selection_populates_once(self):
        self.harness._scene_packages_stack_index = 3
        self.harness._load_current_settings_page()
        self.harness._load_current_settings_page()
        self.assertEqual(self.refreshes, [True])

    def test_explicit_earlier_refresh_avoids_duplicate_first_population(self):
        self.harness._refresh_settings_scene_packages()
        self.harness._scene_packages_stack_index = 3
        self.harness._load_current_settings_page()
        self.assertEqual(self.refreshes, [True])

    def test_deferred_factory_wrapper_is_attached_and_registered(self):
        shown = self.pending_page()
        wrapper = self.page
        additions = []
        ready_during_factory = []
        def factory():
            ready_during_factory.append(self.harness._settings_autosave_ready)
            return wrapper
        self.page = SimpleNamespace(_settings_page_factory=factory, layout=lambda: SimpleNamespace(addWidget=additions.append))
        self.harness._load_current_settings_page()
        self.harness._load_current_settings_page()
        self.assertEqual(ready_during_factory, [False])
        self.assertTrue(self.harness._settings_autosave_ready)
        self.assertEqual(shown, [True])
        self.assertEqual(additions, [wrapper])
        self.assertIs(self.harness._settings_scroll_areas[3], wrapper._settings_scroll_area)

    def test_unvisited_scroll_position_survives_navigation_snapshot(self):
        h = self.harness
        h.sidebar_tree = SimpleNamespace(topLevelItemCount=lambda: 0, verticalScrollBar=lambda: SimpleNamespace(value=lambda: 0))
        h._sidebar_search_expansion = None
        h._initial_navigation_state = {'page_scroll_positions': {'3': 240, '4': 180}}
        h._appearance_scroll_areas = {}
        h._settings_scroll_areas = {3: Area(), 4: Area()}
        h._settings_scroll_areas[4].setWidget(object())
        self.assertEqual(h.navigation_state()['page_scroll_positions'], {'3': 240, '4': 0})


os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QScrollArea, QSizePolicy, QLineEdit
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, 'PySide6 unavailable')
class QtWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.harness_class = type('Harness', (), methods({'_wrap_settings_page', '_attach_settings_page_content'}, dict(globals())))

    def test_owned_hidden_draft_survives_attachment_and_revisit(self):
        h = self.harness_class()
        content = QWidget()
        layout = QVBoxLayout(content)
        draft = QLineEdit('original')
        layout.addWidget(draft)
        page = h._wrap_settings_page('Page', content)
        try:
            self.assertIs(content.parentWidget(), page)
            self.assertTrue(content.isHidden())
            self.assertIsNone(page._settings_scroll_area.widget())
            draft.setText('edited before visit')
            page.show()
            self.app.processEvents()
            self.assertTrue(h._attach_settings_page_content(page))
            self.app.processEvents()
            self.assertIs(page._settings_scroll_area.widget(), content)
            self.assertTrue(content.isVisible())
            self.assertEqual(draft.text(), 'edited before visit')
            self.assertFalse(h._attach_settings_page_content(page))
        finally:
            page.close()
            page.deleteLater()

    def test_non_scrolling_wrapper_remains_immediate(self):
        h = self.harness_class()
        content = QWidget()
        page = h._wrap_settings_page('Page', content, scroll=False)
        try:
            self.assertIs(content.parentWidget(), page)
            self.assertFalse(h._attach_settings_page_content(page))
        finally:
            page.deleteLater()


if __name__ == '__main__':
    unittest.main()
