import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import unittest
from pathlib import Path
from types import SimpleNamespace
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QColor
from PySide6.QtWidgets import QApplication, QWidget, QListWidget, QListWidgetItem
from chi_rho_studio.media_bake_indicator import (
    MediaBakeIndicators, capture_library_requests, rebake_oven_icon, BAKE_WARNING_ROLE,
    set_media_picker_missing_tooltip,
)

app = QApplication.instance() or QApplication([])


class Worker:
    def __init__(self):
        self.generation = 0
        self.result = None
        self.closed = False
    def invalidate(self):
        self.generation += 1
        self.result = None
    def submit(self, requests):
        self.generation += 1
        self.requests = requests
        return self.generation
    def take_result(self):
        result, self.result = self.result, None
        return result
    def close(self):
        self.closed = True


class IndicatorTests(unittest.TestCase):
    def setUp(self):
        self.owner = QWidget()
        self.owner.media_list = QListWidget(self.owner)
        self.owner.i18n = SimpleNamespace(tr=lambda key, fallback: fallback)
        self.worker = Worker()
        self.controller = MediaBakeIndicators(self.owner, self.worker)
        for name, source in [("Same title", "host"), ("Same title", "guest"), ("Video", "host")]:
            item = QListWidgetItem(name)
            item.setData(Qt.UserRole, {"media_id": "same" if source == "guest" or name == "Same title" else "video",
                                      "media_source": source})
            item.setToolTip("Existing tooltip")
            self.owner.media_list.addItem(item)
        self.owner.media_list.setCurrentRow(2)
    def tearDown(self):
        self.controller.timer.stop()
        self.worker.close()
        self.owner.close()
    def test_stale_marks_host_only_without_changing_label_selection_or_data(self):
        widget = self.owner.media_list
        before = [(widget.item(i).text(), widget.item(i).data(Qt.UserRole)) for i in range(3)]
        self.controller.refresh([object()])
        self.worker.result = (self.controller.generation, [("same", "stale"), ("video", "current")])
        self.controller.apply_results()
        self.assertTrue(widget.item(0).icon().isNull())
        self.assertTrue(widget.item(0).data(BAKE_WARNING_ROLE))
        self.assertFalse(widget.item(1).data(BAKE_WARNING_ROLE))
        self.assertTrue(widget.item(1).icon().isNull())
        self.assertTrue(widget.item(2).icon().isNull())
        self.assertIn("Needs Re-Bake", widget.item(0).toolTip())
        self.assertIn("Existing tooltip", widget.item(0).toolTip())
        self.assertEqual(widget.currentRow(), 2)
        self.assertEqual(before, [(widget.item(i).text(), widget.item(i).data(Qt.UserRole)) for i in range(3)])
    def test_missing_tooltip_and_bake_warning_survive_either_refresh_order(self):
        item = self.owner.media_list.item(0)
        item.setToolTip("")
        set_media_picker_missing_tooltip(item, "")
        self.controller.refresh([object()])
        set_media_picker_missing_tooltip(item, "Managed file is missing")
        self.worker.result = (self.controller.generation, [("same", "stale")])
        self.controller.apply_results()
        self.assertTrue(item.toolTip().startswith("Managed file is missing\n"))
        self.assertEqual(item.toolTip().count("Needs Re-Bake"), 1)

        set_media_picker_missing_tooltip(item, "")
        self.assertNotIn("Managed file is missing", item.toolTip())
        self.assertIn("Needs Re-Bake", item.toolTip())
        self.controller.refresh([object()])
        self.worker.result = (self.controller.generation, [("same", "current")])
        self.controller.apply_results()
        self.assertFalse(item.data(BAKE_WARNING_ROLE))
        self.assertEqual(item.toolTip(), "")

    def test_current_clears_warning_and_old_generations_do_not_mark_new_rows(self):
        self.controller.refresh([object()])
        old = self.controller.generation
        self.controller.refresh([object()])
        self.worker.result = (old, [("same", "stale")])
        self.controller.apply_results()
        self.assertTrue(self.owner.media_list.item(0).icon().isNull())
        self.worker.result = (self.controller.generation, [("same", "stale")])
        self.controller.apply_results()
        self.worker.result = (self.controller.generation, [("same", "current")])
        self.controller.apply_results()
        item = self.owner.media_list.item(0)
        self.assertTrue(item.icon().isNull())
        self.assertEqual(item.toolTip(), "Existing tooltip")
    def test_icon_draws_on_light_dark_and_high_dpi(self):
        icon = rebake_oven_icon()
        self.assertFalse(icon.isNull())
        for color in ["#ffffff", "#202020"]:
            image = QImage(48, 48, QImage.Format_ARGB32)
            image.fill(QColor(color))
            painter = QPainter(image)
            icon.paint(painter, 0, 0, 48, 48)
            painter.end()
            self.assertGreater(sum(image.pixelColor(x,y).name() != color
                for x in range(48) for y in range(48)), 100)


class CaptureTests(unittest.TestCase):
    def test_saved_scene_theme_selected_and_only_host_editable_sources_captured(self):
        widget = QListWidget()
        manifest = {"schema": "chi-rho-studio.scene", "version": 1, "uses": [],
                    "controls": [{"id": "theme", "type": "theme", "label": "Theme",
                                  "allow_crs_themes": True, "themes": [], "default": "crs:media"}]}
        logical = {"id": "source", "kind": "html", "crs_scene_manifest": manifest,
                   "crs_scene_values": {"theme": "crs:chosen"}}
        library = SimpleNamespace(root=Path("."), get=lambda key: None,
                                  editable_source_for=lambda key: logical if key == "baked" else None)
        for key, source in [("baked", "host"), ("baked", "guest"), ("video", "host")]:
            item = QListWidgetItem(key)
            item.setData(Qt.UserRole, {"media_id": key, "media_source": source})
            widget.addItem(item)
        owner = SimpleNamespace(media_library=library, user_assets_dir=Path("."),
            church_identity={"name": "Host"}, theme_assignments={"announcement": "media"},
            theme_profiles={"sanctuary": {"name": "Fallback"}, "media": {"name": "Media"},
                            "chosen": {"name": "Chosen"}})
        requests = capture_library_requests(owner, widget)
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].visible_id, "baked")
        self.assertEqual(requests[0].context["effective_theme"]["name"], "Chosen")
        logical["crs_scene_values"]["theme"] = "crs:missing"
        self.assertEqual(capture_library_requests(owner, widget)[0].context["effective_theme"]["name"], "Media")
        self.assertEqual(requests[0].logical["crs_scene_values"]["theme"], "crs:chosen")


if __name__ == "__main__":
    unittest.main()
