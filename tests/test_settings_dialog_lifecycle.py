"""Exercise MainWindow's real Settings lifecycle with an isolated dialog."""
import ast
import copy
from pathlib import Path
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "chi_rho_studio/main_window.py"
tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
main = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MainWindow")
node = copy.deepcopy(next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == "_open_settings_at"))
node.returns = None
for arg in ast.walk(node):
    if isinstance(arg, ast.arg): arg.annotation = None


class LifecycleTests(unittest.TestCase):
    def fixture(self, result=1, failure=None, *, bake_inputs_changed=False, media_changed=False):
        events = []
        settings = {"church_identity": {"name": "Original"}}
        class Dialog:
            _scene_library_changed = False
            def __init__(self, *args, **kwargs): events.append("construct")
            def exec(self):
                events.append("exec")
                if failure == "exec": raise RuntimeError("exec failed")
                if bake_inputs_changed:
                    settings["church_identity"]["name"] = "Edited"
                return result
            def navigation_state(self): return {}
            def hymn_library_changed(self): return False
            def media_library_changed(self): return media_changed
            def workspace_change_request(self): return None
            def values(self):
                events.append("read-values")
                if failure == "values": raise RuntimeError("read failed")
                return {}
            def deleteLater(self): events.append("dispose")
        owner = SimpleNamespace(
            _active_settings_dialog=None, queue_previews_enabled=True,
            _settings_navigation_state={}, db=None, hymn_db=None,
            media_library=None, template_manager=None, catalog=None,
            workspace=None, i18n=SimpleNamespace(tr=lambda key, fallback: fallback),
            _settings_snapshot=lambda: settings, _queue_thumbnail_appearance_signatures=lambda: {},
            _refresh_media_library=lambda: events.append("picker"),
            _refresh_queue_labels=lambda **kwargs: events.append("queue labels"),
            _refresh_output_settings_pending_state=lambda: None,
            _refresh_queue_thumbnails_after_settings=lambda *args, **kwargs: None,
        )
        namespace = {"copy": copy, "SettingsDialog": Dialog,
                     "refresh_media_bake_indicators": lambda owner: events.append("bake indicators"),
                     "QDialog": SimpleNamespace(DialogCode=SimpleNamespace(Accepted=1))}
        module = ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[]))
        exec(compile(module, str(SOURCE), "exec"), namespace)
        return owner, namespace["_open_settings_at"], events

    def test_controls_survive_until_values_are_read_then_dispose(self):
        owner, opening, events = self.fixture()
        opening(owner, None)
        self.assertEqual(events, ["construct", "exec", "read-values", "dispose"])
        self.assertIsNone(owner._active_settings_dialog)

    def test_cancelled_dialog_is_disposed(self):
        owner, opening, events = self.fixture(result=0)
        opening(owner, None)
        self.assertEqual(events, ["construct", "exec", "dispose"])

    def test_exception_clears_active_reference_and_disposes(self):
        for failure in ("exec", "values"):
            with self.subTest(failure=failure):
                owner, opening, events = self.fixture(failure=failure)
                with self.assertRaises(RuntimeError): opening(owner, None)
                self.assertEqual(events[-1], "dispose")
                self.assertEqual(events.count("dispose"), 1)
                self.assertIsNone(owner._active_settings_dialog)

    def test_bake_context_refreshes_once_even_when_dialog_is_cancelled(self):
        for media_changed, refresh in (
            (False, ["bake indicators"]),
            (True, ["picker", "queue labels"]),
        ):
            with self.subTest(media_changed=media_changed):
                owner, opening, events = self.fixture(
                    result=0, bake_inputs_changed=True, media_changed=media_changed,
                )
                opening(owner, None)
                self.assertEqual(events, ["construct", "exec", *refresh, "dispose"])

    def test_existing_dialog_is_raised_without_disposal(self):
        owner, opening, events = self.fixture()
        owner._active_settings_dialog = SimpleNamespace(
            raise_=lambda: events.append("raise"),
            activateWindow=lambda: events.append("activate"))
        opening(owner, None)
        self.assertEqual(events, ["raise", "activate"])


if __name__ == "__main__": unittest.main()
