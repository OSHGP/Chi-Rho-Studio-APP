"""Exercise the production Hymn tab layout with a session-owned divider."""
import ast
from pathlib import Path
from unittest.mock import Mock
import unittest
from test_media_divider_layout_contract import ns as media_ns, app
from PySide6.QtWidgets import QLabel, QLineEdit, QMenu, QListWidget, QGroupBox, QVBoxLayout, QCheckBox
from PySide6.QtGui import QAction
from chi_rho_studio.operator_text import CompactListDelegate, ElidingLabel

source = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'
tree = ast.parse(source.read_text(encoding='utf-8'))
node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_hymn_tab')
ns = dict(media_ns, QLabel=QLabel, QLineEdit=QLineEdit, QAction=QAction,
          FilterChecklistMenu=QMenu, _HymnLibraryListWidget=QListWidget,
          CompactListDelegate=CompactListDelegate, ElidingLabel=ElidingLabel,
          _configure_compact_button=lambda *args, **kwargs: None)
exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), ns)

class HymnDividerTests(unittest.TestCase):
    def setUp(self):
        self.host = Mock()
        self.host.i18n.tr.side_effect = lambda key, fallback: fallback
        self.visuals = QGroupBox('Output Visuals')
        layout = QVBoxLayout(self.visuals)
        for text in ('Filter', 'Card', 'Use Random', 'Background', 'Use Random'):
            layout.addWidget(QCheckBox(text))
        self.host._front_scene_image_group.return_value = self.visuals
        self.tab = ns['_hymn_tab'](self.host)
        self.tab.resize(420, 850)
        self.tab.show()
        for index in range(30):
            self.host.hymn_list.addItem(f'Hymn {index}')
        self.host.hymn_list.setCurrentRow(15)
        app.processEvents()

    def tearDown(self):
        self.tab.close()
        self.tab.deleteLater()
        app.processEvents()

    def test_long_details_and_controls_leave_library_steady(self):
        splitter = self.host.hymn_content_splitter
        before = splitter.sizes()
        geometry = self.host.hymn_list.geometry()
        rect = self.host.hymn_list.visualItemRect(self.host.hymn_list.item(15))
        self.host.hymn_details.setText('Long hymn details\n' * 20)
        self.visuals.hide()
        self.host.hymn_search.setText('Hymn')
        app.processEvents()
        self.assertEqual(splitter.sizes(), before)
        self.assertEqual(self.host.hymn_list.geometry(), geometry)
        self.assertEqual(self.host.hymn_list.visualItemRect(self.host.hymn_list.item(15)), rect)
        self.assertGreater(splitter.widget(1).verticalScrollBar().maximum(), 0)

    def test_custom_split_and_arrangement_survive_tab_visibility(self):
        splitter = self.host.hymn_content_splitter
        splitter.setSizes([600, 200])
        self.host.hymn_arrangement.addItems(['Verse 1', 'Chorus', 'Verse 2'])
        self.host.hymn_title_page_combo.setEnabled(True)
        self.host.hymn_title_page_combo.setCurrentIndex(2)
        app.processEvents()
        before = splitter.sizes()
        self.tab.hide()
        self.tab.show()
        app.processEvents()
        self.assertEqual(splitter.sizes(), before)
        self.assertEqual(self.host.hymn_arrangement.count(), 3)
        self.assertEqual(self.host.hymn_title_page_combo.currentData(), 'title')
        self.assertGreater(splitter.widget(1).verticalScrollBar().maximum(), 0)

if __name__ == '__main__':
    unittest.main()
