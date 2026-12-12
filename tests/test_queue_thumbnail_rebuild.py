"""Exercise explicit recapture without opening a Qt window or starting CEF."""

import ast
import copy
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from chi_rho_studio.queue_thumbnails import (
    assign_new_occurrence_id, occurrence_id, occurrence_thumbnail_path,
)


ROOT = Path(__file__).resolve().parents[1]


def methods(filename, class_name, names, scope):
    path = ROOT / "chi_rho_studio" / filename
    tree = ast.parse(path.read_text(encoding="utf-8"))
    owner = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name)
    selected = [node for node in owner.body if isinstance(node, ast.FunctionDef) and node.name in names]
    future = ast.parse("from __future__ import annotations").body
    exec(compile(ast.Module(body=[*future, *selected], type_ignores=[]), str(path), "exec"), scope)
    return {name: scope[name] for name in names}


class QueueThumbnailRebuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main_scope = dict(copy=copy, occurrence_id=occurrence_id,
                              occurrence_thumbnail_path=occurrence_thumbnail_path)
        cls.main_methods = methods("main_window.py", "MainWindow", (
            "_rebuild_queue_thumbnail", "_schedule_queue_thumbnail", "_enqueue_queue_thumbnail",
        ), cls.main_scope)
        cls.renderer_scope = dict(Path=Path, os=os, time=time, Qt=Mock())
        cls.renderer_methods = methods("cef_custom_html.py", "CefQueueThumbnailRenderer", (
            "enqueue", "_start_next", "_save_thumbnail", "_finish_active", "set_server_url",
        ), cls.renderer_scope)

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.callbacks = []
        timer = SimpleNamespace(singleShot=lambda delay, *args: self.callbacks.append(args[-1]))
        self.main_scope["QTimer"] = self.renderer_scope["QTimer"] = timer
        self.item = {"type": "text", "reference": "Sunday"}
        self.uid = assign_new_occurrence_id(self.item)
        self.active_root = root / "guest"
        self.active_root.mkdir()
        self.path = occurrence_thumbnail_path(self.active_root, self.item)
        self.path.write_bytes(b"existing portable preview")
        self.host_path = occurrence_thumbnail_path(root, self.item)
        self.host_path.write_bytes(b"parked Host preview")

        self.renderer = Mock(_pending=[], _active=None, _versions={}, _publish_revision=0,
                             _frame_serial=0, _token="fixture", _url="http://127.0.0.1/")
        self.renderer._ensure_channel.return_value = True
        self.renderer.output_server.set_settings_preview_state.return_value = True
        self.renderer.session.show_url.return_value = True
        self.bind(self.renderer, self.renderer_methods)

        self.window = Mock(queue=[self.item], queue_previews_enabled=True,
                           _pending_queue_thumbnail_submissions={}, _service_plan_open_active=False)
        self.window._saved_queue_media_issue.return_value = ""
        self.window._queue_thumbnail_directory.return_value = self.active_root
        self.window._queue_thumbnail_renderer_state.return_value = {"content_type": "text"}
        self.window.cef_custom_html.enqueue_queue_thumbnail.side_effect = self.renderer.enqueue
        self.bind(self.window, self.main_methods)

    @staticmethod
    def bind(target, implementations):
        for name, implementation in implementations.items():
            setattr(target, name, implementation.__get__(target))

    def drain(self):
        while self.callbacks:
            self.callbacks.pop(0)()

    def test_current_cache_is_replaced_only_after_a_successful_frame(self):
        saved_item = copy.deepcopy(self.item)
        self.window._schedule_queue_thumbnail(self.item)
        self.drain()
        self.window.cef_custom_html.enqueue_queue_thumbnail.assert_not_called()

        self.window._rebuild_queue_thumbnail(self.item)
        self.drain()
        self.assertEqual(self.renderer._active["destination"], self.path)
        self.assertEqual(self.path.read_bytes(), b"existing portable preview")
        self.renderer._finish_active(save=False)
        self.assertEqual(self.path.read_bytes(), b"existing portable preview")

        self.window._rebuild_queue_thumbnail(self.item)
        self.drain()
        image = self.renderer._last_image.copy.return_value.scaled.return_value
        self.renderer._last_image.copy.return_value.isNull.return_value = False
        image.isNull.return_value = False
        image.save.side_effect = lambda filename, kind: Path(filename).write_bytes(b"new preview")
        self.renderer._finish_active(save=True)
        self.assertEqual(self.path.read_bytes(), b"new preview")
        self.assertEqual(self.host_path.read_bytes(), b"parked Host preview")
        self.assertEqual(self.window.queue, [saved_item])
        self.window._save_session.assert_not_called()
        self.window._show_item.assert_not_called()

    def test_disabled_retired_and_opening_queues_do_not_rebuild(self):
        self.window.queue_previews_enabled = False
        self.window._rebuild_queue_thumbnail(self.item)
        self.window.queue_previews_enabled = True
        self.window._service_plan_open_active = True
        self.window._rebuild_queue_thumbnail(self.item)
        self.window._service_plan_open_active = False
        self.window.queue = [dict(self.item)]
        self.window._rebuild_queue_thumbnail(self.item)
        self.drain()
        self.window.cef_custom_html.enqueue_queue_thumbnail.assert_not_called()
        self.assertEqual(self.path.read_bytes(), b"existing portable preview")

    def test_pending_rebuild_remains_forced_after_server_change(self):
        self.renderer.cancel_all.side_effect = self.renderer._pending.clear
        self.window._rebuild_queue_thumbnail(self.item)
        self.callbacks.pop(0)()
        self.renderer.set_server_url("http://127.0.0.1:8090/")
        self.assertTrue(self.renderer._pending[0]["replace_existing"])
        self.drain()
        self.assertEqual(self.renderer._active["occurrence_id"], self.uid)


if __name__ == "__main__":
    unittest.main()
