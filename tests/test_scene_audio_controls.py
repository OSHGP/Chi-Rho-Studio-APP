"""Exercise production scene controls without starting the full CRS/CEF app."""
from __future__ import annotations
import ast
import copy
import importlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import types
import unittest
import uuid
from urllib.parse import quote, unquote

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtWidgets

ROOT = Path(__file__).resolve().parents[1]
pkg = types.ModuleType("_scene_audio_test_crs")
pkg.__path__ = [str(ROOT / "chi_rho_studio")]
sys.modules[pkg.__name__] = pkg
manifest = importlib.import_module(pkg.__name__ + ".html_scene_manifest")
duration = importlib.import_module(pkg.__name__ + ".scene_duration_editor")


def production_class(filename, name, methods=None, extra=None):
    tree = ast.parse((ROOT / "chi_rho_studio" / filename).read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)
    if methods is not None:
        cls.body = [n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in methods]
        cls.bases = []
    ns = {**{name: getattr(QtWidgets, name) for name in ("QWidget", "QVBoxLayout", "QHBoxLayout", "QPushButton", "QLabel", "QFileDialog", "QFormLayout", "QLayout", "QPlainTextEdit", "QSizePolicy")}, "Qt": QtCore.Qt, "QTimer": QtCore.QTimer, "Signal": QtCore.Signal, "Path": Path,
          "copy": copy, "json": json, "uuid": uuid, "quote": quote, "shutil": shutil,
          "MediaLibraryError": ValueError, "HTML_SCENE_AUDIO_EXTENSIONS": {".mp3", ".ogg", ".wav"},
          "MEDIA_LIBRARY_VERSION": 1, "MEDIA_LIBRARY_FORMAT": "chi-rho-media-library", "_safe_slug": lambda v, fallback: v if re.fullmatch(r"[a-z0-9-]+", v) else fallback}
    ns.update(extra or {})
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), cls], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), filename, "exec"), ns)
    return ns[name]


class Translator:
    def tr(self, key, fallback):
        return fallback


class DurationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_seconds_and_colon_normalize_and_invalid_drafts_keep_last_valid(self):
        editor = duration.SceneDurationEdit()
        for raw, expected in [("15", "00:15"), ("75", "01:15"), (" 01:15 ", "01:15"), ("3600", "60:00"), ("0", "00:00")]:
            editor.setText(raw)
            self.assertEqual(editor.text(), expected)
            editor.editingFinished.emit()
            self.assertEqual(QtWidgets.QLineEdit.text(editor), expected)
        editor.setText("00:15")
        for raw in ["", "bad", "1:99", "-1", "3601", "60:01", "١٥"]:
            editor.setText(raw)
            self.assertEqual(editor.text(), "00:15")
            self.assertTrue(editor._error_action.isVisible())
            self.assertIn("last valid", editor.toolTip())
        editor.setText("20")
        self.assertEqual(editor.text(), "00:20")
        self.assertFalse(editor._error_action.isVisible())

    def test_text_changed_observers_read_new_valid_value_or_previous_on_error(self):
        editor = duration.SceneDurationEdit()
        observed = []
        editor.textChanged.connect(lambda *_: observed.append(editor.text()))
        editor.setText("15")
        editor.setText("oops")
        self.assertEqual(observed, ["00:15", "00:15"])


class AudioTests(unittest.TestCase):
    setUpClass = classmethod(DurationTests.setUpClass.__func__)
    def test_filename_is_literal_and_clear_preserves_managed_url_contract(self):
        Editor = production_class("main_window.py", "_HtmlSceneAudioEditor")
        editor = Editor("/user-assets/opaque.wav", translator=Translator(), display_name_callback=lambda url: "<Piano & organ>.wav")
        self.assertEqual(editor.filename_label.text(), "<Piano & organ>.wav")
        self.assertEqual(editor.filename_label.textFormat(), QtCore.Qt.TextFormat.PlainText)
        self.assertEqual(editor.value(), "/user-assets/opaque.wav")
        changed = []
        editor.valueChanged.connect(changed.append)
        editor._clear()
        self.assertEqual(changed, [""])
        self.assertEqual(editor.filename_label.text(), "No audio selected")
        editor.setValue("/user-assets/old.wav")
        old = Editor("/user-assets/old.wav", translator=Translator())
        self.assertEqual(old.filename_label.text(), "old.wav")

    def test_original_filename_saved_reloaded_and_owned_by_item(self):
        Library = production_class("media_library.py", "MediaLibrary", {"get", "_html_scene_assets_root", "install_html_scene_audio_asset", "html_scene_audio_filename", "save", "_payload"})
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "Piano.wav"
            source.write_bytes(b"test audio asset")
            lib = Library()
            lib.root = root
            lib.index_path = root / "library.json"
            lib._items = {"one": {"id": "one", "kind": "html", "crs_scene_manifest": {}}, "two": {"id": "two", "kind": "html", "crs_scene_manifest": {}}}
            url = lib.install_html_scene_audio_asset("one", source)
            self.assertNotIn("Piano", url)
            stored = root / unquote(url.removeprefix("/user-assets/"))
            self.assertEqual(stored.read_bytes(), source.read_bytes())
            lib._items = {v["id"]: v for v in json.loads(lib.index_path.read_text())["items"]}
            self.assertEqual(lib.html_scene_audio_filename("one", url), "Piano.wav")
            self.assertEqual(lib.html_scene_audio_filename("two", url), "")
            self.assertEqual(lib.html_scene_audio_filename("missing", url), "")
            bad = root / "bad.txt"
            bad.write_text("not audio")
            with self.assertRaises(ValueError):
                lib.install_html_scene_audio_asset("one", bad)

    def test_visibility_reacts_to_choose_clear_without_resetting_values(self):
        Editor = production_class("main_window.py", "_HtmlSceneAudioEditor")
        Host = production_class("main_window.py", "MediaDetailsDialog", {"_register_scene_control_visibility", "_refresh_scene_control_visibility", "_wire_scene_control_visibility"})
        host = Host()
        audio = Editor("", translator=Translator())
        value = QtWidgets.QLineEdit("00:15")
        widget = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(widget)
        form.addRow("Music", audio)
        form.addRow("Offset", value)
        host.media = {}
        host.scene_control_editors = {"music": ("audio", audio)}
        host._scene_control_values = lambda: {"music": audio.value()}
        host._scene_control_visibility_rows = []
        host._register_scene_control_visibility(form, value, {"visible_when": {"control": "music", "not_equals": ""}})
        host._wire_scene_control_visibility()
        host._refresh_scene_control_visibility()
        self.assertFalse(form.isRowVisible(value))
        audio.setValue("/user-assets/song.wav")
        audio.valueChanged.emit(audio.value())
        self.assertTrue(form.isRowVisible(value))
        audio._clear()
        self.assertFalse(form.isRowVisible(value))
        self.assertEqual(value.text(), "00:15")

    def test_repeatable_audio_presence_uses_same_choose_clear_rule(self):
        Editor = production_class("main_window.py", "_HtmlSceneAudioEditor")
        Form = production_class("main_window.py", "_HtmlSceneRepeatableForm")
        Host = production_class("main_window.py", "_HtmlSceneRepeatableEditor", {"_refresh_row_visibility", "_wire_row_visibility"}, {"_HtmlSceneRepeatableForm": Form})
        host = Host()
        host.child_controls = [{"id": "offset", "visible_when": {"control": "music", "not_equals": ""}}]
        host._refresh_row_geometry = lambda record: None
        host._repack_rows_after_visibility = lambda record: None
        widget = QtWidgets.QWidget()
        form = Form()
        widget.setLayout(form)
        audio = Editor("", translator=Translator())
        offset = duration.SceneDurationEdit()
        offset.setText("15")
        form.addRow("Music", audio)
        form.addRow("Offset", offset)
        record = {"form": form, "child_editors": {"music": ("audio", audio), "offset": ("text", offset)}}
        host._wire_row_visibility(record)
        host._refresh_row_visibility(record)
        self.assertTrue(form._field_rows[offset].isHidden())
        audio.setValue("/user-assets/a.wav")
        audio.valueChanged.emit(audio.value())
        self.assertFalse(form._field_rows[offset].isHidden())
        audio._clear()
        self.assertTrue(form._field_rows[offset].isHidden())
        self.assertEqual(offset.text(), "00:15")
        self.app.processEvents()


class ManifestTests(unittest.TestCase):
    def normalize(self, controls):
        return manifest._normalize_controls(controls)

    def test_duration_format_and_audio_presence_only(self):
        controls = [{"id": "music", "type": "audio", "label": "Music"}, {"id": "offset", "type": "text", "label": "Offset", "format": "duration", "default": "00:00", "visible_when": {"control": "music", "not_equals": ""}}]
        result = self.normalize(controls)
        self.assertEqual(result[1]["format"], "duration")
        for target in ["anything.wav", False]:
            invalid = copy.deepcopy(controls)
            invalid[1]["visible_when"]["not_equals"] = target
            with self.assertRaises(manifest.HtmlSceneManifestError):
                self.normalize(invalid)
        for change in [{"format": "javascript"}, {"church_identity": True}, {"type": "multiline"}]:
            invalid = copy.deepcopy(controls)
            invalid[1].update(change)
            with self.assertRaises(manifest.HtmlSceneManifestError):
                self.normalize(invalid)


if __name__ == "__main__":
    unittest.main()
