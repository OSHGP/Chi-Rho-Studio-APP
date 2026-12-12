"""Actual Qt filter clicks and production front/Settings matching methods."""
import ast
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPoint, Qt, QCoreApplication, QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget, QToolButton
from chi_rho_studio.filter_checklist import FilterChecklistMenu
from chi_rho_studio.scene_visual_filter import scene_visual_matches_filter
ROOT = Path(__file__).resolve().parents[1]
names = {'_front_scene_visuals', '_settings_scene_package_filter_accepts',
         '_front_scene_image_filter_menu_about_to_show', '_front_scene_image_filter_all_triggered',
         '_front_scene_image_filter_keyword_toggled', '_sync_front_scene_image_filter_checks'}
tree = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
methods = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names]
namespace = {'scene_visual_matches_filter': scene_visual_matches_filter}
exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(
    name='Filters', bases=[], keywords=[], body=methods, decorator_list=[])], type_ignores=[])),
    '<CRS visual filters>', 'exec'), namespace)
Filters = namespace['Filters']

class VisualFilterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.owner = QWidget()

    def tearDown(self):
        self.owner.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.app.processEvents()

    def test_typed_alternatives_phrases_and_exact_keywords(self):
        visual = {'name': 'Christmas Pine', 'description': 'Rustic wood framed with lights.', 'keywords': ['Jesus', 'wood']}
        for query in ('Jes', 'CHRISTMA', 'rustic wood framed', 'absent, Jes', ' , '):
            self.assertTrue(scene_visual_matches_filter(visual, query), query)
        for query in ('rustic lights', 'wood framed Christmas', 'absent'):
            self.assertFalse(scene_visual_matches_filter(visual, query), query)
        self.assertTrue(scene_visual_matches_filter(visual, 'JESUS', exact=True))
        for query in ('Jes', 'Christmas', 'rustic wood framed'):
            self.assertFalse(scene_visual_matches_filter(visual, query, exact=True), query)

    def test_front_and_settings_use_same_search(self):
        f = Filters()
        visuals = [{'name': 'Christmas Pine', 'description': 'Rustic wood framed', 'keywords': ['winter']},
                   {'title': 'Jesus', 'keywords': ['Cross']}]
        f.template_manager = SimpleNamespace(list_scene_visuals=lambda *a, **kw: visuals)
        f.scene_package_keyword_filter = QLineEdit()
        for query in ('Jes,Christma,rustic wood framed', 'rustic wood framed', 'Cross', 'absent'):
            f.scene_package_keyword_filter.setText(query)
            self.assertEqual(f._front_scene_visuals('card', keyword=query),
                             [v for v in visuals if f._settings_scene_package_filter_accepts(v)])
        self.assertEqual(f._front_scene_visuals('card', keyword='Christma', exact=True), [])

    def test_many_keywords_stay_open_scroll_and_reopen(self):
        menu = FilterChecklistMenu(self.owner)
        for i in range(200):
            action = menu.addAction('Keyword ' + str(i)); action.setCheckable(True)
        for direction in (Qt.LeftToRight, Qt.RightToLeft):
            menu.setLayoutDirection(direction)
            menu.popup(QPoint(30, 30)); self.app.processEvents()
            scroll = menu._checklist_action.defaultWidget()
            self.assertLessEqual(menu.height(), 380)
            self.assertGreater(scroll.verticalScrollBar().maximum(), 0)
            for index in (1, 2):
                row = scroll.widget().layout().itemAt(index).widget()
                previous = menu.actions()[index].isChecked()
                x = row.width() - 8 if direction == Qt.RightToLeft else 8
                QTest.mouseClick(row, Qt.LeftButton, pos=QPoint(x, row.height() // 2))
                self.assertEqual(menu.actions()[index].isChecked(), not previous)
                self.assertTrue(menu.isVisible())
            row.setFocus(); previous = menu.actions()[2].isChecked()
            QTest.keyClick(row, Qt.Key_Space)
            self.assertEqual(menu.actions()[2].isChecked(), not previous)
            QTest.keyClick(row, Qt.Key_Escape)
            self.assertFalse(menu.isVisible())
        menu.clear(); self.assertEqual(menu.actions(), [])

    def test_popup_is_anchored_to_button_after_layout(self):
        bounds = self.app.primaryScreen().availableGeometry()
        self.owner.setGeometry(bounds.left() + 20, bounds.top() + 20,
                               bounds.width() - 40, bounds.height() - 40)
        button = QToolButton(self.owner)
        button.setGeometry(260, bounds.height() - 100, 30, 25)
        menu = FilterChecklistMenu(button)
        button.setMenu(menu)
        for i in range(100):
            action = menu.addAction('Keyword ' + str(i)); action.setCheckable(True)
        self.owner.show(); self.app.processEvents()
        for direction in (Qt.LeftToRight, Qt.RightToLeft):
            button.setLayoutDirection(direction)
            anchor = button.mapToGlobal(QPoint(0, 0))
            menu.popup(anchor); self.app.processEvents()
            self.assertEqual(menu.y() + menu.height(), anchor.y())
            expected_x = anchor.x() if direction == Qt.LeftToRight else anchor.x() + button.width() - menu.width()
            self.assertEqual(menu.x(), expected_x)
            self.assertTrue(bounds.contains(menu.geometry()))
            menu.hide()
        button.move(260, 30)
        menu.popup(button.mapToGlobal(QPoint(0, 0))); self.app.processEvents()
        self.assertEqual(menu.y(), button.mapToGlobal(QPoint(0, button.height())).y())
        menu.hide()

    def test_production_keyword_selection_and_all(self):
        f = Filters(); menu = FilterChecklistMenu(self.owner); entry = QLineEdit('Jes')
        state = []
        f._front_scene_image_controls = {'bible': {'filter_menu': menu, 'filter': entry}}
        f.i18n = SimpleNamespace(tr=lambda key, fallback: fallback)
        f._front_scene_image_exact_keywords = lambda kind: list(state)
        f._front_scene_image_filter_value = lambda widget: widget.text()
        f._front_scene_image_keyword_options = lambda kind: ['Winter', 'Rustic']
        def set_keywords(kind, values, clear_search):
            state[:] = values
            if clear_search: entry.clear()
        f._set_front_scene_image_exact_keywords = set_keywords
        f._front_scene_image_filter_changed = lambda *args, **kw: None
        menu.aboutToShow.connect(lambda: f._front_scene_image_filter_menu_about_to_show('bible'))
        menu.popup(QPoint(30, 30)); self.app.processEvents()
        layout = menu._checklist_action.defaultWidget().widget().layout()
        layout.itemAt(2).widget().click(); layout.itemAt(3).widget().click()
        self.assertEqual(state, ['Winter', 'Rustic'])
        self.assertFalse(menu.actions()[0].isChecked())
        self.assertEqual(entry.text(), '')
        self.assertTrue(menu.isVisible())
        layout.itemAt(0).widget().click()
        self.assertEqual(state, [])
        self.assertFalse(layout.itemAt(2).widget().isChecked())
        self.assertFalse(layout.itemAt(3).widget().isChecked())
        self.assertTrue(menu.isVisible()); menu.hide()

    def test_all_refreshes_blocked_signals_and_dynamic_contents(self):
        menu = FilterChecklistMenu(self.owner)
        all_action = menu.addAction('All'); all_action.setCheckable(True)
        other = menu.addAction('Winter'); other.setCheckable(True); other.setChecked(True)
        def reset(_checked):
            blocked = other.blockSignals(True); other.setChecked(False); other.blockSignals(blocked)
        all_action.triggered.connect(reset)
        menu.popup(QPoint(30, 30)); self.app.processEvents()
        scroll = menu._checklist_action.defaultWidget()
        scroll.widget().layout().itemAt(0).widget().click()
        self.assertFalse(scroll.widget().layout().itemAt(1).widget().isChecked())
        self.assertTrue(menu.isVisible()); menu.hide()
        menu.aboutToShow.connect(lambda: (menu.clear(), menu.addAction('New collection')))
        menu.popup(QPoint(30, 30)); self.app.processEvents()
        self.assertEqual([a.text() for a in menu.actions()], ['New collection']); menu.hide()

if __name__ == '__main__': unittest.main()
