"""Exercise the production Settings action without starting the whole app."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from chi_rho_studio.html_package_update_dialog import HtmlPackageUpdateDialog


class EntryPointTests(unittest.TestCase):
    def method(self):
        path = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_settings_update_html_packages')
        module = ast.Module(body=[method], type_ignores=[])
        calls = []
        namespace = {'__name__': 'chi_rho_studio._update_action_test', '__package__': 'chi_rho_studio',
                     'Path': Path, 'QFileDialog': SimpleNamespace(getOpenFileName=lambda *a: ('update.zip', ''))}
        exec(compile(module, str(path), 'exec'), namespace)
        owner = SimpleNamespace(
            guest_mode=False, guest_media_library=None,
            media_library=SimpleNamespace(root=Path('/test/media'), get=lambda item_id: {'crs_scene_baked_media_id': 'existing-baked'}),
            translator=SimpleNamespace(tr=lambda key, fallback: fallback),
            _dialog_initial_path=lambda *a: '/test/media',
            _remember_dialog_selection=lambda *a: calls.append(('remember', a)),
            _checked_settings_media_ids=lambda: ['unchanged-check'],
            _refresh_settings_media_results=lambda **kw: calls.append(('refresh', kw)),
            _refresh_settings_media_dependents=lambda: calls.append(('dependents',)),
            parent_window=SimpleNamespace(_schedule_media_html_thumbnail=lambda *a, **kw: calls.append(('thumbnail',))),
        )
        return namespace['_settings_update_html_packages'], owner, calls, namespace

    def test_guest_modes_return_before_opening_or_mutating_host_library(self):
        action, owner, calls, namespace = self.method()
        namespace['QFileDialog'] = SimpleNamespace(getOpenFileName=lambda *a: self.fail('Guest must not open update picker'))
        owner.guest_mode = True; action(owner)
        owner.guest_mode = False; owner.guest_media_library = object(); action(owner)
        self.assertEqual(calls, [])

    def test_cancelled_picker_has_no_changes(self):
        action, owner, calls, namespace = self.method()
        namespace['QFileDialog'] = SimpleNamespace(getOpenFileName=lambda *a: ('', ''))
        action(owner)
        self.assertEqual(calls, [])

    def test_host_refresh_preserves_checked_ids_and_does_not_rebuild_baked_thumbnail(self):
        action, owner, calls, _ = self.method()
        class Dialog:
            updated_ids = ['source']
            def __init__(self, *args): pass
            def exec(self): calls.append(('exec',))
            def dispose(self): calls.append(('dispose',))
            def deleteLater(self): calls.append(('delete',))
        with patch('chi_rho_studio.html_package_update_dialog.HtmlPackageUpdateDialog', Dialog):
            action(owner)
        self.assertTrue(owner._media_library_changed)
        self.assertIn(('refresh', {'checked_ids': {'unchanged-check'}}), calls)
        self.assertNotIn(('thumbnail',), calls)
        self.assertEqual(calls[-2:], [('dispose',), ('delete',)])


if __name__ == '__main__':
    unittest.main()
