"""Run the real page/dependency/refresh methods without starting renderers."""
import ast
import copy
from pathlib import Path
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "chi_rho_studio/main_window.py"
TREE = ast.parse(SOURCE.read_text(encoding="utf-8"))


def method(class_name, name, **globals_):
    cls = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == class_name)
    node = copy.deepcopy(next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name))
    node.decorator_list = []
    for child in ast.walk(node):
        if isinstance(child, ast.arg): child.annotation = None
        if isinstance(child, ast.FunctionDef): child.returns = None
    ns = globals_
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), str(SOURCE), "exec"), ns)
    return ns[name]


class Signal:
    def __init__(self): self.slots = []
    def connect(self, slot): self.slots.append(slot)


class Control:
    def __init__(self):
        self.textChanged = Signal()
        self.currentIndexChanged = Signal()
        self.toggled = Signal()


class AppearanceTests(unittest.TestCase):
    def test_editor_factory_runs_once_and_does_not_build_siblings(self):
        calls = []
        def page(key):
            return SimpleNamespace(_settings_page_factory=lambda: calls.append(key) or object(),
                                   layout=lambda: SimpleNamespace(addWidget=lambda value: None))
        pages = [page("bible"), page("hymn")]
        owner = SimpleNamespace(_appearance_page_indices={"bible": 0, "hymn": 1},
                                appearance_center_stack=SimpleNamespace(widget=lambda i: pages[i]),
                                _settings_autosave_ready=True, _appearance_stack_index=3,
                                _connect_appearance_preview_controls=lambda: None,
                                _restore_loaded_settings_scroll_positions=lambda *args, **kw: None)
        ensure = method("SettingsDialog", "_ensure_appearance_editor",
                        QTimer=SimpleNamespace(singleShot=lambda delay, fn: fn()))
        ensure(owner, "bible"); ensure(owner, "bible")
        self.assertEqual(calls, ["bible"])
        self.assertTrue(hasattr(pages[1], "_settings_page_factory"))
        self.assertTrue(owner._settings_autosave_ready)
        ensure(owner, "hymn")
        self.assertEqual(calls, ["bible", "hymn"])

    def test_dynamic_preview_connections_are_not_duplicated(self):
        panel = SimpleNamespace(typographyFeedback=Signal())
        owner = SimpleNamespace(appearance_preview=panel,
                                _appearance_card_height_calculated=lambda: None,
                                _appearance_typography_feedback=lambda: None,
                                _appearance_preview_changed=lambda: None,
                                theme_combo=Control(), theme_name_entry=Control(),
                                theme_primary=SimpleNamespace(entry=Control()))
        connect = method("SettingsDialog", "_connect_appearance_preview_controls")
        connect(owner)
        owner.idle_title_entry = Control()
        connect(owner); connect(owner)
        self.assertEqual(len(panel.typographyFeedback.slots), 1)
        self.assertEqual(len(owner.theme_combo.currentIndexChanged.slots), 1)
        self.assertEqual(len(owner.theme_name_entry.textChanged.slots), 1)
        self.assertEqual(len(owner.theme_primary.entry.textChanged.slots), 1)
        self.assertEqual(len(owner.idle_title_entry.textChanged.slots), 1)

    def test_unbuilt_theme_editor_does_not_read_widgets(self):
        method("SettingsDialog", "_theme_selected")(SimpleNamespace())

    def test_presentation_sample_requests_only_its_selected_source(self):
        calls = []
        class Stop(Exception): pass
        def ensure(key): calls.append(key); raise Stop()
        owner = SimpleNamespace(appearance_preview=SimpleNamespace(
            sample_text_combo=SimpleNamespace(currentData=lambda: "hymn")),
            _presentation_theme_for_preview=lambda: {}, _ensure_appearance_editor=ensure)
        preview = method("SettingsDialog", "_presentation_preview_state")
        for sample, expected in [("presentation_media", "announcement"), ("presentation_card", "hymn")]:
            with self.assertRaises(Stop): preview(owner, sample)
            self.assertEqual(calls[-1], expected)


class MediaTests(unittest.TestCase):
    def test_hidden_media_page_does_not_hash_or_populate(self):
        owner = SimpleNamespace(settings_stack=SimpleNamespace(currentIndex=lambda: 0), _media_stack_index=2)
        method("SettingsDialog", "_refresh_settings_media_results")(owner)

    def test_selected_media_page_reaches_refresh(self):
        class Reached(Exception): pass
        def reached(*args): raise Reached()
        owner = SimpleNamespace(settings_stack=SimpleNamespace(currentIndex=lambda: 2), _media_stack_index=2,
                                _settings_media_available_type_filter_actions=lambda: {})
        with self.assertRaises(Reached):
            method("SettingsDialog", "_refresh_settings_media_results", _set_checked_filter_count=reached)(owner)


class ImageRefreshTests(unittest.TestCase):
    def fixture(self):
        calls = []; warnings = []
        owner = SimpleNamespace(_refresh_front_card_sizing_warning=warnings.append,
            _refresh_front_scene_image_controls_for_queue_selection=lambda **kw: calls.append(kw))
        return owner, calls, warnings

    def test_typography_and_blur_edits_do_not_reset_image_choices(self):
        owner, calls, warnings = self.fixture()
        method("MainWindow", "_refresh_front_images_after_scene_settings")(
            owner, {"bible": {"font_size": 50, "card_blur": 0}},
            {"bible": {"font_size": 48, "card_blur": 50}})
        self.assertEqual(calls, [])
        self.assertEqual(warnings, ["bible"])

    def test_image_changes_refresh_only_affected_scene(self):
        owner, calls, warnings = self.fixture()
        method("MainWindow", "_refresh_front_images_after_scene_settings")(
            owner, {"hymn": {"background_image_id": "old"}},
            {"hymn": {"background_image_id": "new"}})
        self.assertEqual(calls, [{"use_defaults": True, "content_types": ("hymn",)}])


if __name__ == "__main__": unittest.main()
