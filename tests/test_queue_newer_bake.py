"""Queue revision comparison and explicit adoption, without Qt/CEF startup."""

import ast
import copy
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock


ROOT = Path(__file__).resolve().parents[1]
module_spec = importlib.util.spec_from_file_location(
    "queue_bake_indicator", ROOT / "chi_rho_studio/queue_bake_indicator.py"
)
module = importlib.util.module_from_spec(module_spec)
module_spec.loader.exec_module(module)
newer_named_bake = module.newer_named_bake


OLD = {
    "id": "old", "kind": "html", "title": "Map-Route",
    "crs_scene_bake": {"version": 1}, "crs_named_bake_id": "route",
}
NEW = {
    "id": "new", "kind": "html", "title": "Map-Route",
    "crs_scene_bake": {"version": 1}, "crs_named_bake_id": "route",
    "source": {"root": "items/new"},
}
OTHER = {
    "id": "other", "kind": "html", "title": "Map-Overview",
    "crs_scene_bake": {"version": 1}, "crs_named_bake_id": "overview",
}
SOURCE = {
    "id": "package", "crs_named_revision_ids": ["old", "new", "other"],
    "crs_named_bakes": [
        {"id": "route", "baked_media_id": "new"},
        {"id": "overview", "baked_media_id": "other"},
    ],
}


class Library:
    def __init__(self, *, file_exists=True):
        self.records = {v["id"]: copy.deepcopy(v) for v in (OLD, NEW, OTHER)}
        self.owner = copy.deepcopy(SOURCE)
        self.file_exists = file_exists

    def get(self, media_id):
        return copy.deepcopy(self.records.get(media_id))

    def named_owner(self, media_id):
        if media_id in self.owner["crs_named_revision_ids"]:
            return copy.deepcopy(self.owner)
        return None

    def source_path(self, record):
        return SimpleNamespace(is_file=lambda: self.file_exists)

    def source_url(self, record):
        return "file:///items/" + record["id"] + "/index.html"

    def is_presentation_eligible(self, record):
        return record["id"] in {NEW["id"], OTHER["id"]}


def queued(media_id="old", **extra):
    return {"type": "media", "media_kind": "html", "media_id": media_id, **extra}


tree = ast.parse((ROOT / "chi_rho_studio/main_window.py").read_text(encoding="utf-8"))
method_names = (
    "_prepared_media_queue_update_item", "update_selected_media",
    "_update_and_take_prepared_selection",
)
methods = [
    next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == name)
    for name in (*method_names, "_queue_media_identity", "_media_queue_source_path")
]
namespace = {
    "newer_named_bake": newer_named_bake,
    "copy": copy,
    "MediaLibraryError": Exception,
    "Path": Path,
}
exec(compile(ast.Module(body=methods, type_ignores=[]), "main_window.py", "exec"), namespace)


class Host:
    for name in method_names:
        locals()[name] = namespace[name]

    def __init__(self, library=None, item=None):
        self.media_library = library or Library()
        self.queue = [item or queued()]
        self.queue_list = SimpleNamespace(currentRow=lambda: 0)
        self._selected_media_queue_item = Mock(return_value={
            **queued(), "reference": "Map-Route",
            "html_remember_last_view": True,
            "video_muted": True, "video_output_volume": 34,
        })
        self._html_media_uses_audio_controls = Mock(return_value=True)
        self.i18n = SimpleNamespace(tr=lambda key, default: default)
        self._apply_front_scene_image_selection = Mock()
        self._replace_selected_queue_item = Mock()
        self._load_queue_item_into_editor = Mock()
        self._active_selection_type = Mock(return_value="media")
        self._prepared_item = Mock()
        self._saved_queue_media_issue = Mock(return_value="")


class NewerBakeTests(TestCase):
    def test_only_older_revision_of_same_host_preset_is_flagged(self):
        library = Library()
        self.assertEqual(newer_named_bake(queued(), library)["id"], "new")
        self.assertIsNone(newer_named_bake(queued("new"), library))
        self.assertIsNone(newer_named_bake(queued("other"), library))
        self.assertIsNone(newer_named_bake(queued(_guest_media=True), library))
        self.assertIsNone(newer_named_bake({"type": "media", "media_kind": "video", "media_id": "old"}, library))
        library.owner["crs_named_bakes"] = [library.owner["crs_named_bakes"][1]]
        self.assertIsNone(newer_named_bake(queued(), library))

    def test_adopted_legacy_revision_is_matched_by_stable_preset(self):
        library = Library()
        library.records["old"].pop("crs_named_bake_id")
        library.owner["crs_named_legacy_entry_id"] = "route"
        self.assertEqual(newer_named_bake(queued(), library)["id"], "new")

    def test_prepared_update_retains_occurrence_choices_without_mutating_queue(self):
        host = Host()
        result = host._prepared_media_queue_update_item()
        self.assertEqual(result["media_id"], "new")
        self.assertEqual(result["html_url"], "file:///items/new/index.html")
        self.assertTrue(result["html_remember_last_view"])
        self.assertTrue(result["video_muted"])
        self.assertEqual(result["video_output_volume"], 34)
        self.assertEqual(host.queue[0]["media_id"], "old")
        host._selected_media_queue_item.return_value["media_id"] = "other"
        self.assertEqual(host._prepared_media_queue_update_item()["media_id"], "other")

    def test_missing_new_revision_does_not_replace_old_occurrence(self):
        host = Host(library=Library(file_exists=False))
        with self.assertRaises(ValueError):
            host._prepared_media_queue_update_item()
        self.assertEqual(host.queue[0]["media_id"], "old")

    def test_update_actions_use_prepared_new_revision(self):
        host = Host()
        host.update_selected_media()
        updated = host._replace_selected_queue_item.call_args.args[0]
        self.assertEqual(updated["media_id"], "new")
        host._load_queue_item_into_editor.assert_called_once_with(updated)

        host = Host()
        host._prepared_item.return_value = {"type": "media", "media_id": "new", "reference": "Map-Route"}
        host._update_and_take_prepared_selection()
        host._replace_selected_queue_item.assert_called_once_with(
            host._prepared_item.return_value, take_live=True
        )
        host._load_queue_item_into_editor.assert_called_once_with(host._prepared_item.return_value)


if __name__ == "__main__":
    main()
