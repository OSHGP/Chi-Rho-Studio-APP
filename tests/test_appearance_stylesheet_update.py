import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QLabel, QToolTip

from chi_rho_studio.application_appearance import apply_application_appearance
from chi_rho_studio.tooltip_style import configure_tooltips, _tooltip_style


class StylesheetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_switch_restores_combined_rules_once_and_preserves_tooltip_layout(self):
        app = self.app
        unrelated = 'QComboBox QAbstractItemView { min-width: 120px; }'
        app.setStyleSheet(unrelated)
        tooltip = QLabel('A long tooltip sentence. ' * 60, None, Qt.WindowType.ToolTip)
        apply_application_appearance(app, 'dark')
        try:
            for mode in ('light', 'dark', 'light', 'dark'):
                with self.subTest(mode=mode):
                    with patch.object(app, 'setStyleSheet', wraps=app.setStyleSheet) as setter:
                        apply_application_appearance(app, mode)
                    self.assertEqual([call.args[0] for call in setter.call_args_list],
                                     ['', unrelated + '\n' + _tooltip_style(mode)])
                    tooltip.show()
                    app.processEvents()
                    self.assertTrue(tooltip.wordWrap())
                    self.assertLessEqual(tooltip.maximumWidth(), 520)
                    self.assertIn('padding: 6px 8px;', app.styleSheet())
                    for role in (QPalette.ColorRole.ToolTipBase, QPalette.ColorRole.ToolTipText):
                        self.assertEqual(tooltip.palette().color(role), QToolTip.palette().color(role))
                    self.assertEqual(QToolTip.palette().color(QPalette.ColorRole.ToolTipBase).name(),
                                     '#363636' if mode == 'dark' else '#d0d0d0')
                    tooltip.hide()
        finally:
            tooltip.close()
            tooltip.deleteLater()

    def test_same_mode_does_not_reapply_style_palette_or_stylesheet(self):
        app = self.app
        apply_application_appearance(app, 'dark')
        with patch.object(app, 'setStyleSheet', wraps=app.setStyleSheet) as stylesheet, \
                patch.object(app, 'setStyle', wraps=app.setStyle) as style, \
                patch.object(app, 'setPalette', wraps=app.setPalette) as palette:
            apply_application_appearance(app, 'dark')
        stylesheet.assert_not_called()
        style.assert_not_called()
        palette.assert_not_called()

    def test_standalone_configuration_preserves_rules_and_reuses_filter(self):
        app = self.app
        app.setStyleSheet('QPushButton { margin: 2px; }')
        configure_tooltips(app, 'dark')
        installed_filter = app._crs_tooltip_layout
        configure_tooltips(app, 'light')
        self.assertEqual(app.styleSheet(), 'QPushButton { margin: 2px; }\n' + _tooltip_style('light'))
        self.assertIs(app._crs_tooltip_layout, installed_filter)


if __name__ == '__main__':
    unittest.main()
