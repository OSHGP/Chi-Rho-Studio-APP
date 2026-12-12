"""Exercise the Qt table and Settings callbacks against real local locale files."""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from chi_rho_studio.bible_catalog import preferred_catalog_language_codes
from chi_rho_studio.download_messages import download_error_text, download_failure_payload
from chi_rho_studio.i18n import BUILTIN_LOCALES, TranslationManager, translation_digest
from chi_rho_studio.language_catalog import LanguageCatalog, installed_language_catalog_state


ROOT = Path(__file__).resolve().parents[1]
HAS_QT = importlib.util.find_spec("PySide6") is not None


@unittest.skipUnless(HAS_QT, "PySide6 is required for the offscreen Language Manager test")
class LanguageManagerLocalRefreshTests(unittest.TestCase):
    def test_application_language_has_one_click_and_keyboard_help_button(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QEvent, QPoint, QSize, Qt
        from PySide6.QtGui import QIcon
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import (
            QApplication, QGroupBox, QStyle, QStyleOptionGroupBox, QToolButton, QWidget,
        )
        from chi_rho_studio.text_safety import plain_text_tooltip

        app = QApplication.instance() or QApplication([])
        source_path = ROOT / "chi_rho_studio" / "main_window.py"
        tree = ast.parse(source_path.read_bytes())
        classes = [node for node in tree.body if isinstance(node, ast.ClassDef)
                   and node.name in {"_InfoToolButton", "_InfoGroupBox"}]
        settings = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                        and node.name == "SettingsDialog")
        page = next(node for node in settings.body if isinstance(node, ast.FunctionDef)
                    and node.name == "_application_page")
        start = next(i for i, node in enumerate(page.body)
                     if isinstance(node, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == "language_group" for t in node.targets))
        end = next(i for i in range(start, len(page.body)) if isinstance(page.body[i], ast.If))
        block = ast.Module(body=classes + page.body[start:end], type_ignores=[])
        tooltip = Mock()
        translator = TranslationManager(ROOT / "locales")
        namespace = {
            "QEvent": QEvent, "QPoint": QPoint, "QSize": QSize, "Qt": Qt,
            "QGroupBox": QGroupBox, "QStyle": QStyle, "QStyleOptionGroupBox": QStyleOptionGroupBox,
            "QToolButton": QToolButton, "QWidget": QWidget, "QToolTip": tooltip,
            "_operator_icon": lambda *_: QIcon(),
            "plain_text_tooltip": plain_text_tooltip, "tr": translator.tr,
        }
        for locale, title, completion, modified in (
            ("en-US", "Application Language", "Translation completion", "Locally Modified"),
            ("ru-RU", "Язык приложения", "Полнота перевода", "Изменён локально"),
        ):
            with self.subTest(locale=locale):
                translator.set_locale(locale)
                exec(compile(block, str(source_path), "exec"), namespace)
                group = namespace["language_group"]
                self.addCleanup(group.close)
                group.show()
                app.processEvents()
                self.assertIsInstance(group, namespace["_InfoGroupBox"])
                self.assertEqual(group.title(), title)
                button = group.info_button
                self.assertEqual(group.findChildren(namespace["_InfoToolButton"]), [button])
                self.assertEqual(button.accessibleName(), title)
                self.assertIn(completion, button.accessibleDescription())
                self.assertIn(modified, button.accessibleDescription())

                tooltip.reset_mock()
                self.assertTrue(button.event(QEvent(QEvent.Type.ToolTip)))
                tooltip.showText.assert_not_called()
                button.click()
                tooltip.showText.assert_called_once()
                self.assertEqual(tooltip.showText.call_args.args[1],
                                 plain_text_tooltip(button.accessibleDescription()))
                tooltip.reset_mock()
                QTest.keyClick(button, Qt.Key.Key_Space)
                tooltip.showText.assert_called_once()
                group.close()

    def test_local_operations_refresh_version_and_review_without_network(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import (
            QApplication, QComboBox, QLabel, QListWidget, QListWidgetItem,
            QMessageBox, QPushButton, QWidget,
        )
        from chi_rho_studio.language_manager import LanguageManager

        app = QApplication.instance() or QApplication([])
        source_path = ROOT / "chi_rho_studio" / "main_window.py"
        source = ast.parse(source_path.read_bytes())
        settings = next(
            node for node in source.body
            if isinstance(node, ast.ClassDef) and node.name == "SettingsDialog"
        )
        # Keep Settings' production handlers and real widgets without starting
        # the rest of the application, the output server, or modal dialogs.
        names = {
            "_compact_language_name", "_confirm_language_replace",
            "_install_language_path", "_installed_language_selection_changed",
            "_language_catalog_entry_for_locale", "_language_catalog_selection_changed",
            "_language_catalog_state", "_language_catalog_state_text",
            "_language_display_label", "_language_download_completed",
            "_language_download_failed", "_language_installed_message",
            "_populate_language_catalog", "_refresh_installed_languages",
            "_refresh_language_combo", "_remove_selected_language",
            "_select_data", "_selected_language_catalog_entry",
        }
        owner_class = ast.ClassDef(
            name="Owner", bases=[ast.Name(id="QWidget", ctx=ast.Load())], keywords=[],
            body=[method for method in settings.body if isinstance(method, ast.FunctionDef)
                  and method.name in names], decorator_list=[],
        )
        box = Mock(StandardButton=QMessageBox.StandardButton)
        box.question.return_value = QMessageBox.StandardButton.Yes
        namespace = {
            "__name__": __name__,
            "__package__": "chi_rho_studio",
            "QWidget": QWidget,
            "QComboBox": QComboBox,
            "QListWidgetItem": QListWidgetItem,
            "Qt": Qt,
            "Path": Path,
            "re": re,
            "QMessageBox": box,
            "download_error_text": download_error_text,
            "download_failure_payload": download_failure_payload,
            "BUILTIN_LOCALES": BUILTIN_LOCALES,
            "preferred_catalog_language_codes": preferred_catalog_language_codes,
            "installed_language_catalog_state": installed_language_catalog_state,
            "_operator_icon": lambda *_args: QIcon(),
        }
        module = ast.fix_missing_locations(ast.Module(body=[owner_class], type_ignores=[]))
        exec(compile(module, str(source_path), "exec"), namespace)

        with TemporaryDirectory() as directory:
            root = Path(directory)
            locales = root / "locales"
            locales.mkdir()
            (locales / "en-US.json").write_bytes((ROOT / "locales" / "en-US.json").read_bytes())
            older = {
                "meta": {
                    "locale": "es-US", "name": "Español", "format_version": 3,
                    "version": "1.0.1", "native_review": {"status": "not_reviewed"},
                },
                "app": {"title": "Anterior"},
            }
            alias = locales / "zz-older-spanish.json"
            old_bytes = json.dumps(older).encode("utf-8")
            alias.write_bytes(old_bytes)
            updated = {
                "meta": dict(older["meta"], version="1.0.2"),
                "app": {"title": "Actualizado"},
            }
            updated["meta"]["native_review"] = {
                "status": "reviewed", "translation_sha256": translation_digest(updated),
            }
            raw = json.dumps(updated).encode("utf-8")

            owner = namespace["Owner"]()
            self.addCleanup(owner.close)
            owner.translator = TranslationManager(locales)
            owner.parent_window = None
            owner.language_catalog = LanguageCatalog(root / "catalog.json")
            entry = {
                "locale": "es-US", "name": "Español", "version": "1.0.2",
                "download_url": "https://example.invalid/es-US.json",
                "sha256": hashlib.sha256(raw).hexdigest(),
                "native_review": {
                    "status": "reviewed", "translation_sha256": translation_digest(updated),
                },
            }
            owner.language_catalog.save_entries(
                [entry], source_url="https://example.invalid/languages.json",
            )
            cached = owner.language_catalog.cache_path.read_bytes()
            owner._language_catalog_entries = owner.language_catalog.entries()
            owner._installed_languages = {}
            owner._catalog_languages = set()
            owner._catalog_known_application_languages = set()
            owner._catalog_entries_loaded = False
            owner._language_download_thread = None
            owner.language_combo = QComboBox(owner)
            owner.available_language_combo = QComboBox(owner)
            owner.installed_language_list = QListWidget(owner)
            owner.language_catalog_details = QLabel(owner)
            for name in ("language_import_button", "language_catalog_install_button",
                         "language_remove_button", "language_refresh_button"):
                setattr(owner, name, QPushButton(owner))
            owner.language_manager = manager = LanguageManager(owner)
            manager.search.setText("es-US")
            manager.filters["update"].setChecked(False)

            def cells():
                self.assertEqual(manager.table.rowCount(), 1)
                return tuple(manager.table.item(0, column).text() for column in (4, 7))

            def check_update_filter(expected_rows):
                manager.filters["update"].setChecked(True)
                manager.filters["available"].setChecked(False)
                manager.filters["installed"].setChecked(False)
                self.assertEqual(manager.table.rowCount(), expected_rows)
                manager.reset_filters()
                manager.filters["update"].setChecked(False)
                manager.table.selectRow(0)

            with patch.object(owner.language_catalog, "refresh_from_url") as network_refresh:
                owner._refresh_installed_languages()
                self.assertEqual(cells(), ("1.0.1", "Not reviewed"))
                manager.table.selectRow(0)
                self.assertTrue(owner.language_catalog_install_button.isEnabled())
                self.assertEqual(owner.language_catalog_install_button.text(), "Update Selected")
                check_update_filter(1)

                owner._language_download_completed((entry, raw))
                app.processEvents()
                self.assertEqual(cells(), ("1.0.2", "Reviewed"))
                self.assertEqual(manager.selected_locale(), "es-US")
                self.assertEqual(manager.search.text(), "es-US")
                self.assertFalse(manager.filters["update"].isChecked())
                self.assertFalse(owner.language_catalog_install_button.isEnabled())
                self.assertEqual(alias.read_bytes(), old_bytes)

                owner._remove_selected_language()
                self.assertEqual(cells(), ("1.0.1", "Not reviewed"))
                owner._remove_selected_language()
                self.assertEqual(cells(), ("—", "Reviewed"))
                self.assertTrue(owner.language_catalog_install_button.isEnabled())
                owner._language_download_completed((entry, raw))
                self.assertEqual(cells(), ("1.0.2", "Reviewed"))
                owner._remove_selected_language()

                unverified = dict(updated, meta=dict(updated["meta"]),
                                  app={"title": "Traducción distinta"})
                imported = root / "manual.json"
                for version, status in (
                    ("1.0.2", "Locally Modified"),
                    ("1.0.3", "Newer than Catalog"),
                ):
                    unverified["meta"]["version"] = version
                    imported.write_text(json.dumps(unverified), encoding="utf-8")
                    owner._install_language_path(imported)
                    self.assertEqual(cells(), (version, "Not reviewed"))
                    self.assertEqual(manager.table.item(0, 6).text(), status)
                    self.assertEqual(manager.selected_locale(), "es-US")
                    self.assertEqual(owner.language_catalog_install_button.text(), "Install Catalog Version…")
                    self.assertEqual(owner.language_catalog_install_button.toolTip(), "")
                    check_update_filter(0)
                network_refresh.assert_not_called()
                box.warning.assert_not_called()

            self.assertEqual(owner.language_catalog.cache_path.read_bytes(), cached)
            self.assertEqual(manager.table.horizontalHeaderItem(7).toolTip(), "")


if __name__ == "__main__":
    unittest.main()
