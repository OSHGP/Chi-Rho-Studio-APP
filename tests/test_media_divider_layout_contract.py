"""Verify the real front Media layout keeps its library steady as controls change."""
import ast
import os
from pathlib import Path
from unittest.mock import Mock
from chi_rho_studio.operator_text import configure_compact_list
from chi_rho_studio.control_reminders import set_control_reminder
import unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QFormLayout, QScrollArea, QFrame, QSplitter, QSizePolicy, QGroupBox,
    QListWidget, QComboBox, QPushButton, QToolButton, QCheckBox, QSpinBox)

app = QApplication.instance() or QApplication([])

class InfoGroup(QGroupBox):
    def __init__(self, title):
        super().__init__(title)
        self.info_button = QToolButton(self)

class AudioEditor(QWidget):
    def __init__(self, _i18n):
        super().__init__()
        layout = QVBoxLayout(self)
        self.mute_check = QCheckBox('Mute')
        self.mute_button = self.mute_check
        self.loop_check = QCheckBox('Loop')
        self.link_check = QCheckBox('Link volumes')
        self.output_volume_spin = QSpinBox()
        self.presentation_volume_spin = QSpinBox()
        for control in (self.mute_check, self.loop_check, self.link_check,
                        self.output_volume_spin, self.presentation_volume_spin):
            layout.addWidget(control)

source = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'
tree = ast.parse(source.read_text(encoding='utf-8'))
node = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_media_tab')
ns = dict(globals(), _InfoGroupBox=InfoGroup, VideoAudioSettingsEditor=AudioEditor,
          QTimer=Mock(), NamedBakeFrontPanel=lambda _owner: QWidget(),
          HtmlViewChoice=lambda _owner: QWidget())
exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), ns)

class MediaDividerTests(unittest.TestCase):
    def setUp(self):
        self.host = Mock()
        self.host.i18n.tr.side_effect = lambda key, fallback: fallback
        self.visuals = QGroupBox('Output Visuals')
        layout = QVBoxLayout(self.visuals)
        for text in ('Filter', 'Background', 'Use Random'):
            layout.addWidget(QCheckBox(text))
        self.host._front_scene_image_group.return_value = self.visuals
        self.tab = ns['_media_tab'](self.host)
        self.tab.resize(400, 850)
        self.tab.show()
        app.processEvents()
        for index in range(30):
            self.host.media_list.addItem(f'Item {index}')
        self.host.media_list.setCurrentRow(15)
        app.processEvents()

    def tearDown(self):
        self.tab.close()
        self.tab.deleteLater()
        app.processEvents()

    def test_selection_controls_do_not_move_library(self):
        splitter = self.host.media_content_splitter
        before = splitter.sizes()
        geometry = self.host.media_list.geometry()
        row_rect = self.host.media_list.visualItemRect(self.host.media_list.item(15))
        for visible in (True, False, True):
            self.host.media_queue_options_group.setVisible(visible)
            self.visuals.setVisible(not visible)
            app.processEvents()
            self.assertEqual(splitter.sizes(), before)
            self.assertEqual(self.host.media_list.geometry(), geometry)
            self.assertEqual(self.host.media_list.visualItemRect(self.host.media_list.item(15)), row_rect)

    def test_custom_split_retained_and_controls_scroll(self):
        splitter = self.host.media_content_splitter
        splitter.setSizes([600, 200])
        self.host.media_queue_options_group.show()
        app.processEvents()
        before = splitter.sizes()
        scroll = splitter.widget(1)
        self.assertIsInstance(scroll, QScrollArea)
        self.assertGreater(scroll.verticalScrollBar().maximum(), 0)
        self.tab.hide()
        self.tab.show()
        app.processEvents()
        self.assertEqual(splitter.sizes(), before)
        self.host.media_queue_options_group.hide()
        app.processEvents()
        self.assertEqual(splitter.sizes(), before)

if __name__ == '__main__':
    unittest.main()
