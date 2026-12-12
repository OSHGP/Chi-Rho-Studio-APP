"""Locale validation, restart persistence, and actual Qt RTL geometry."""
import json
import os
import shutil
import string
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QHBoxLayout, QLineEdit, QWidget
from chi_rho_studio.i18n import TranslationManager, validate_locale_payload
from chi_rho_studio.interface_direction import apply_interface_direction, locale_layout_direction, set_technical_text_direction
from chi_rho_studio.operator_controls import OperatorControlsPanel, _operator_icon
from chi_rho_studio.state import OutputState

ROOT = Path(__file__).resolve().parents[1]


class DirectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        shutil.copyfile(ROOT / 'locales/en-US.json', self.root / 'en-US.json')
        self.pack = ROOT / 'tests/fixtures/locales/he-IL.json'
        self.translator = TranslationManager(self.root)

    def tearDown(self):
        self.app.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.temp.cleanup()

    def test_install_restart_override_and_removal(self):
        info = self.translator.install_locale_file(self.pack)
        self.assertEqual(info['direction'], 'rtl')
        restarted = TranslationManager(self.root, 'he-IL')
        self.assertEqual(apply_interface_direction(self.app, restarted), Qt.LayoutDirection.RightToLeft)
        self.assertEqual(restarted.tr('common.save'), 'שמירה')
        # Missing translation values fall back to English without changing RTL.
        self.assertEqual(restarted.tr('media.tab'), self.translator.tr('media.tab'))
        override = json.loads(self.pack.read_text())
        override['meta']['direction'] = 'ltr'
        restarted.install_locale_bytes(json.dumps(override).encode())
        self.assertEqual(locale_layout_direction(restarted), Qt.LayoutDirection.LeftToRight)
        restarted.remove_locale('he-IL')
        self.assertEqual(restarted.locale, 'en-US')
        self.assertEqual(apply_interface_direction(self.app, restarted), Qt.LayoutDirection.LeftToRight)

    def test_inference_and_invalid_metadata(self):
        base = json.loads(self.pack.read_text())
        base['meta'].pop('direction')
        self.translator.install_locale_bytes(json.dumps(base).encode())
        self.translator.set_locale('he-IL')
        self.assertEqual(locale_layout_direction(self.translator), Qt.LayoutDirection.RightToLeft)
        for value in ['RTL', '', 'auto', None, {}, []]:
            base['meta']['direction'] = value
            with self.assertRaises(ValueError): validate_locale_payload(base)
        self.assertEqual(TranslationManager(self.root, 'missing').locale, 'en-US')

    def test_real_qt_controls_and_technical_fields(self):
        self.translator.install_locale_file(self.pack)
        self.translator.set_locale('he-IL')
        apply_interface_direction(self.app, self.translator)
        window = QWidget()
        window.resize(500, 100)
        row = QHBoxLayout(window)
        checkbox = QCheckBox('הצגת טקסט')
        combo = QComboBox()
        combo.addItems(['עברית', 'English'])
        url = QLineEdit('https://example.invalid/CRS?id=7')
        set_technical_text_direction(url)
        row.addWidget(checkbox)
        row.addWidget(combo)
        row.addWidget(url)
        window.show()
        self.app.processEvents()
        self.assertEqual(window.layoutDirection(), Qt.LayoutDirection.RightToLeft)
        self.assertEqual(combo.layoutDirection(), Qt.LayoutDirection.RightToLeft)
        self.assertGreater(checkbox.x(), combo.x())
        self.assertGreater(combo.x(), url.x())
        self.assertEqual(url.layoutDirection(), Qt.LayoutDirection.LeftToRight)
        self.assertEqual(url.text(), 'https://example.invalid/CRS?id=7')
        window.close()

    def test_operator_arrows_and_scripture_direction_are_independent(self):
        self.translator.install_locale_file(self.pack)
        self.translator.set_locale('he-IL')
        self.app.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        ltr_next = _operator_icon('next').pixmap(24, 24).toImage()
        ltr_play = _operator_icon('play').pixmap(24, 24).toImage()
        apply_interface_direction(self.app, self.translator)
        rtl_previous = _operator_icon('previous').pixmap(24, 24).toImage()
        rtl_play = _operator_icon('play').pixmap(24, 24).toImage()
        self.assertEqual(ltr_next, rtl_previous)
        self.assertEqual(ltr_play, rtl_play)
        panel = OperatorControlsPanel(self.translator)
        self.assertIn('▶', panel.previous_button.text())
        self.assertIn('◀', panel.next_button.text())
        state = OutputState()
        for direction in ['ltr', 'rtl']:
            state.show({'type': 'bible', 'direction': direction,
                        'verses': [{'chapter': 1, 'verse': 1, 'text': 'Fixture'}]})
            self.assertEqual(state.snapshot()['direction'], direction)
        panel.close()

    def test_fixture_keys_and_placeholders(self):
        english = json.loads((ROOT / 'locales/en-US.json').read_text())
        hebrew = json.loads(self.pack.read_text())
        formatter = string.Formatter()
        def walk(values, reference):
            for key, value in values.items():
                self.assertIn(key, reference)
                if isinstance(value, dict): walk(value, reference[key])
                else:
                    fields = lambda text: {name for _, name, _, _ in formatter.parse(text) if name}
                    self.assertEqual(fields(value), fields(reference[key]))
        hebrew.pop('meta')
        walk(hebrew, english)


if __name__ == '__main__': unittest.main()
