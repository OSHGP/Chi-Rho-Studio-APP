"""Exercise the operator library filters and Manage actions."""
from pathlib import Path
import unittest

from chi_rho_studio.i18n import TranslationManager


class FrontLibraryControlsTests(unittest.TestCase):
    def test_main_media_tab_filter_and_type_sort(self):
        project_root = Path(__file__).resolve().parents[1]
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QComboBox, QListWidget
        from chi_rho_studio import main_window

        source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
        media_tab = source.split("def _media_tab", 1)[1].split("def _media_type_filter_changed", 1)[0]
        assert "self.media_type_filter_combo = QComboBox()" in media_tab
        for kind, label in (("all", "All"), ("blank", "Blank"), ("html", "HTML"),
                            ("image", "Image"), ("video", "Video")):
            assert f'"media.filter_{kind}", "{label}"' in media_tab
        assert "self._media_type_filter_changed" in media_tab
        assert "self.media_manage_library_button.clicked.connect(self.open_media_settings)" in media_tab
        english = TranslationManager(project_root / "locales", "en-US")
        russian = TranslationManager(project_root / "locales", "ru-RU")
        assert english.tr("media.filter_all", "") == "All"
        assert russian.tr("media.filter_all", "") == "Все"

        def library(records):
            return SimpleNamespace(list_front_media_items=lambda: records, named_owner=lambda _: None)

        app = QApplication.instance() or QApplication([])
        media_list, filters = QListWidget(), QComboBox()
        by_filter = {
            "all": [("blank", ""), ("html", "host"), ("same", "host"),
                    ("same", "guest"), ("zulu", "host"), ("video", "host")],
            "blank": [("blank", "")],
            "html": [("html", "host")],
            "image": [("same", "host"), ("same", "guest"), ("zulu", "host")],
            "video": [("video", "host")],
        }
        for kind in by_filter:
            filters.addItem(english.tr(f"media.filter_{kind}", kind), kind)

        owner = SimpleNamespace(
            media_list=media_list, media_type_filter_combo=filters, i18n=english,
            media_library=library([
                dict(id="video", title="A video", kind="video"),
                dict(id="zulu", title="Zulu", kind="image"),
                dict(id="same", title="alpha", kind="image"),
                dict(id="html", title="Z HTML", kind="html"),
            ]),
            guest_media_library=library([dict(id="same", title="alpha", kind="image")]),
            queue=[], _selected_media_id="", _media_selected=Mock(),
        )
        main = main_window.MainWindow
        owner._front_media_library_for_source = main._front_media_library_for_source.__get__(owner)

        def rows():
            data = [media_list.item(row).data(Qt.ItemDataRole.UserRole)
                    for row in range(media_list.count())]
            return [(item["media_id"], item["media_source"]) if "media_id" in item
                    else ("blank", "") for item in data]

        try:
            with patch.object(main_window, "refresh_media_bake_indicators"):
                for kind, expected in by_filter.items():
                    filters.setCurrentIndex(filters.findData(kind))
                    main._refresh_media_library(owner, "same", "guest")
                    assert rows() == expected
                    if kind in {"all", "image"}:
                        selected = media_list.currentItem()
                        assert selected.data(Qt.ItemDataRole.UserRole) == {
                            "media_id": "same", "media_source": "guest",
                        }
                        assert selected.text() == "[Image] - alpha [Guest]"
                        main._refresh_media_library(owner, "same")
                        assert media_list.currentItem().data(Qt.ItemDataRole.UserRole)["media_source"] == "guest"
                del owner.media_type_filter_combo
                main._refresh_media_library(owner)
                assert rows() == by_filter["all"]
        finally:
            media_list.close()
            filters.close()
            app.processEvents()

    def test_library_management_actions_live_in_content_tabs(self):
        project_root = Path(__file__).resolve().parents[1]
        source = (project_root / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
        menu_bar = source.split("    def _build_menu_bar", 1)[1].split("    def _action", 1)[0]
        bible_tab = source.split("    def _bible_tab", 1)[1].split("    def _hymn_tab", 1)[0]
        assert 'menu.manage_bibles' not in menu_bar
        assert 'menu.manage_templates' not in menu_bar
        assert 'self.i18n.tr("bible.manage_bibles", "Manage…")' in bible_tab
        assert 'manage_bibles_button.clicked.connect(self.open_bible_settings)' in bible_tab


if __name__ == "__main__":
    unittest.main()
