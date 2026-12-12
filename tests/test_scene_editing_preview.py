"""Exercise production Details methods without launching CEF or the live app."""
import ast
import copy
import json
import os
from pathlib import Path
import tempfile
import types
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QWidget, QLineEdit, QVBoxLayout, QCheckBox
from chi_rho_studio.html_scene_manifest import load_html_scene_manifest, HtmlSceneManifestError

ROOT = Path(__file__).resolve().parents[1]
TREE = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())

def method(class_name, name):
    cls = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == class_name)
    node = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
    env = {'QApplication': QApplication}
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<production method>', 'exec'), env)
    return env[name]

class Panel:
    def __init__(self): self.updates = 0; self.restarts = 0; self.hidden = False
    def schedule_update(self): self.updates += 1
    def restart(self): self.restarts += 1
    def hide(self): self.hidden = True

class Details:
    pass

for name in ('_enter_scene_preview_editing', '_schedule_scene_preview_update',
             '_schedule_scene_authoring_preview_update', '_live_preview_state', '_restart_scene_preview'):
    setattr(Details, name, method('MediaDetailsDialog', name))

class EditingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def make_details(self):
        d = Details()
        d.media = {'kind': 'html', 'crs_scene_manifest': {'settled_preview': True}}
        d.draft_view_check = QCheckBox(); d.draft_view_check.setChecked(True)
        self.addCleanup(d.draft_view_check.deleteLater)
        d.live_preview_panel = Panel(); d._detached_preview_panel = Panel()
        d._detached_preview_dialog = None
        d._scene_church_identity_provider = None
        d._set_scene_preview_reference_errors = lambda *a, **kw: None
        d._refresh_scene_preview_controls = lambda: None
        d._refresh_scene_bake_state = lambda **kw: None
        d._scene_control_values = lambda: {'loop': True, 'title': 'Edited'}
        d.focus = {'control': 'slides', 'index': 2}
        d._scene_repeatable_preview_focus = lambda: d.focus
        d._clear_scene_repeatable_preview_focus = lambda: setattr(d, 'focus', None)
        d.original = {'crs_scene_state': {'controls': {'loop': True}, 'resolved_uses': {}}}
        d._preview_state_provider = lambda *a: d.original
        d._baked_preview_media = lambda: {'kind': 'html'}
        d._shutdown_live_preview = lambda: None
        d._build_live_preview = lambda: None
        return d

    def test_edit_updates_docked_and_enlarged_without_mutating_saved_or_live_state(self):
        d = self.make_details(); before = copy.deepcopy(d.original)
        d._schedule_scene_preview_update()
        state = d._live_preview_state()
        self.assertEqual(state['crs_scene_state']['authoring'],
                         {'repeatable_focus': d.focus, 'preview_mode': 'settled'})
        self.assertEqual(d.original, before)
        self.assertEqual(d._scene_control_values()['loop'], True)
        self.assertEqual(d.live_preview_panel.updates, 1)
        self.assertEqual(d._detached_preview_panel.updates, 1)

    def test_edit_from_baked_selects_draft_without_restart_signal(self):
        d = self.make_details(); d.draft_view_check.setChecked(False)
        toggles = []; d.draft_view_check.toggled.connect(toggles.append)
        d._schedule_scene_preview_update()
        self.assertTrue(d.draft_view_check.isChecked())
        self.assertEqual(toggles, [])
        self.assertEqual(d._live_preview_state()['crs_scene_state']['authoring']['preview_mode'], 'settled')

    def test_restart_clears_focus_and_editing_before_rebuilding_and_restarts_enlarged(self):
        d = self.make_details(); d._schedule_scene_preview_update()
        snapshots = []; d._build_live_preview = lambda: snapshots.append(d._live_preview_state())
        d._detached_preview_dialog = object()
        d._restart_scene_preview()
        self.assertNotIn('authoring', snapshots[0]['crs_scene_state'])
        self.assertFalse(d._scene_preview_editing)
        self.assertEqual(d._detached_preview_panel.restarts, 1)
        self.assertTrue(d.live_preview_panel.hidden)
        d._schedule_scene_preview_update()
        self.assertTrue(d._scene_preview_editing)

    def test_unsupported_package_and_baked_snapshot_do_not_receive_editing_flag(self):
        d = self.make_details(); d.media['crs_scene_manifest'] = {}; d.focus = None
        d._schedule_scene_preview_update()
        self.assertNotIn('authoring', d._live_preview_state()['crs_scene_state'])
        d.media['crs_scene_manifest'] = {'settled_preview': True}
        d._schedule_scene_preview_update(); d.draft_view_check.setChecked(False)
        self.assertNotIn('authoring', d._live_preview_state()['crs_scene_state'])

    def test_show_in_preview_enters_settled_mode(self):
        d = self.make_details(); d._schedule_scene_authoring_preview_update()
        self.assertTrue(d._scene_preview_editing)
        self.assertEqual(d.live_preview_panel.updates, 1)
        self.assertEqual(d._detached_preview_panel.updates, 1)

    def test_edit_selects_actual_repeatable_row_after_reorder(self):
        class Editor(QWidget):
            _emit_changed = method('_HtmlSceneRepeatableEditor', '_emit_changed')
        editor = Editor(); layout = QVBoxLayout(editor)
        editor.preview_focus_enabled = True; editor._preview_focus_record = None
        editor._refresh_rows = lambda: None; selected = []
        editor.changed_callback = lambda: selected.append(editor._preview_focus_record)
        editor.rows = []
        for _ in range(2):
            row = QWidget(editor); row_layout = QVBoxLayout(row); field = QLineEdit(row)
            row_layout.addWidget(field); layout.addWidget(row)
            record = {'widget': row, 'field': field}; editor.rows.append(record)
            field.textChanged.connect(editor._emit_changed)
        editor.show(); editor.activateWindow(); self.app.processEvents()
        target = editor.rows[1]; editor.rows.reverse()
        target['field'].setFocus(); self.app.processEvents(); target['field'].setText('new title')
        self.assertIs(selected[-1], target)
        editor.close(); editor.deleteLater()

    def test_capability_is_optional_boolean_and_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'crs-scene.json'
            data = {'schema':'chi-rho-studio.scene','version':1,'uses':[],'controls':[]}
            path.write_text(json.dumps(data)); self.assertNotIn('settled_preview', load_html_scene_manifest(Path(folder)))
            for value in (True, False):
                data['settled_preview'] = value; path.write_text(json.dumps(data))
                self.assertIs(load_html_scene_manifest(Path(folder))['settled_preview'], value)
            data['settled_preview'] = 'true'; path.write_text(json.dumps(data))
            with self.assertRaises(HtmlSceneManifestError): load_html_scene_manifest(Path(folder))

if __name__ == '__main__': unittest.main()
