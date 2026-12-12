"""Real package normalization plus occurrence/save-scope behavior without Qt."""
from __future__ import annotations
import ast
import copy
import importlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType('_crs_guest_visual_tests')
package.__path__ = [str(ROOT / 'chi_rho_studio')]
sys.modules[package.__name__] = package
TemplateManager = importlib.import_module(package.__name__ + '.template_manager').TemplateManager
visual = importlib.import_module(package.__name__ + '.queue_visual_settings')
main_tree = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
main_class = next(n for n in main_tree.body if isinstance(n, ast.ClassDef) and n.name == 'MainWindow')
settings_class = next(n for n in main_tree.body if isinstance(n, ast.ClassDef) and n.name == 'SettingsDialog')

def compile_function(node, namespace):
    exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), '<real CRS method>', 'exec'), namespace)
    return namespace[node.name]

class GuestVisualTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        bundled = self.root / 'bundled'
        shutil.copytree(ROOT / 'chi_rho_studio/component_packages/bundled/backgrounds/stars', bundled / 'backgrounds/stars')
        self.manager = TemplateManager(self.root / 'installed', bundled)
        self.manager.update_component_visual_defaults('background', 'stars', {'motion_speed': 81, 'animate': False})
        self.host_metadata = self.manager.library_metadata_path.read_bytes()
        for kind, name, defaults, capabilities in (
            ('background', 'quiet.glow', {'motion_speed': 67, 'rotation': 90}, {'animation': True, 'static_mode': True, 'rotation': True}),
            ('background', 'cloud.tunnel', {'motion_speed': 23, 'opening_size': 70}, {'animation': True, 'opening_size': True, 'rotation': True}),
            ('card', 'confined.glass', {'blur': 33, 'frost': 77}, {'blur': True, 'frost': True}),
        ):
            folder = self.root / 'installed' / (kind+'s') / name
            folder.mkdir(parents=True)
            (folder/'manifest.json').write_text(json.dumps({'format_version': 1, 'package_type': kind, 'id': name, 'name': name, 'render_mode': 'html_css', 'fragment': 'fragment.html', 'capabilities': capabilities, 'visual_defaults': defaults}))
            (folder/'fragment.html').write_text('<div></div>')
            (folder/'style.css').write_text('div { opacity: 1; }')

    def test_builtin_stars_export_copy_uses_sender_controls(self):
        host = {'type': 'bible', 'scene_background_id': 'stars'}
        exported = copy.deepcopy(host)
        visual.capture_queue_visual_settings(self.manager, exported)
        self.assertNotIn(visual.QUEUE_VISUAL_SETTINGS, host)
        # Simulate a receiver with different reusable defaults.
        self.manager.update_component_visual_defaults('background', 'stars', {'motion_speed': 12, 'animate': True})
        style = visual.apply_queue_visual_settings(self.manager, exported, {'background_id': 'stars', 'background_motion_speed': 12, 'card_width': 82, 'card_height': 78})
        self.assertEqual(style['background_motion_speed'], 81)
        self.assertFalse(style['background_animate'])
        self.assertEqual((style['card_width'], style['card_height']), (82, 78))

    def test_defaults_are_inherited_when_not_explicitly_selected(self):
        item = {'type': 'bible'}
        visual.capture_queue_visual_settings(self.manager, item)
        self.assertNotIn(visual.QUEUE_VISUAL_SETTINGS, item)
        style = {'background_id': 'stars', 'background_motion_speed': 12}
        self.assertEqual(visual.apply_queue_visual_settings(self.manager, item, style), style)

    def test_four_visuals_keep_separate_values_without_host_writes(self):
        for role, name, key, requested in (
            ('background', 'stars', 'motion_speed', 44),
            ('background', 'quiet.glow', 'rotation', 55),
            ('background', 'cloud.tunnel', 'opening_size', 10),
            ('card', 'confined.glass', 'frost', 92),
        ):
            with self.subTest(name=name):
                first = {f'scene_{role}_id': name}
                second = copy.deepcopy(first)
                visual.capture_queue_visual_settings(self.manager, first)
                visual.capture_queue_visual_settings(self.manager, second)
                original = visual.queue_visual_values(self.manager, second, role, name)[key]
                visual.store_queue_visual_values(self.manager, first, role, name, {key: requested})
                self.assertEqual(visual.queue_visual_values(self.manager, first, role, name)[key], requested)
                self.assertEqual(visual.queue_visual_values(self.manager, second, role, name)[key], original)
        self.assertEqual(self.manager.library_metadata_path.read_bytes(), self.host_metadata)

    def test_host_resave_preserves_loaded_plan_controls(self):
        item = {'scene_background_id': 'stars'}
        visual.store_queue_visual_values(self.manager, item, 'background', 'stars', {'motion_speed': 42})
        visual.capture_queue_visual_settings(self.manager, item)
        self.assertEqual(visual.queue_visual_values(self.manager, item, 'background', 'stars')['motion_speed'], 42)

    def test_save_and_reopen_preserves_temporary_controls(self):
        item = {'type': 'bible', 'scene_background_id': 'stars'}
        visual.store_queue_visual_values(self.manager, item, 'background', 'stars', {'motion_speed': 42})
        restored = json.loads(json.dumps(item))
        visual.capture_queue_visual_settings(self.manager, restored)
        self.assertEqual(visual.queue_visual_values(self.manager, restored, 'background', 'stars')['motion_speed'], 42)
        self.assertEqual(self.manager.library_metadata_path.read_bytes(), self.host_metadata)

    def test_mismatched_visual_and_layout_injection_are_ignored(self):
        item = {'scene_card_id': 'confined.glass'}
        visual.store_queue_visual_values(self.manager, item, 'card', 'confined.glass', {'frost': 5000, 'card_width': 1, 'obs_scene': 'foreign'})
        style = visual.apply_queue_visual_settings(self.manager, item, {'card_id': 'confined.glass', 'card_width': 82})
        self.assertEqual(style['card_frost'], 100)
        self.assertEqual(style['card_width'], 82)
        self.assertNotIn('obs_scene', style)
        item['scene_card_id'] = 'another.card'
        self.assertEqual(visual.apply_queue_visual_settings(self.manager, item, {'card_id': 'confined.glass'}), {'card_id': 'confined.glass'})

    def test_guest_details_save_calls_occurrence_update_without_library_edit(self):
        method = next(n for n in settings_class.body if isinstance(n, ast.FunctionDef) and n.name == '_settings_show_scene_package_details')
        save = next(n for n in method.body if isinstance(n, ast.FunctionDef) and n.name == 'save_current')
        calls = []
        parent = types.SimpleNamespace(_update_service_plan_component_visual_settings=lambda *args: calls.append(args))
        item = {'scene_background_id': 'stars'}
        dummy = types.SimpleNamespace(_scene_package_component=lambda *key: self.manager.get_background('stars'))
        ns = {'self': dummy, 'guest_details': True, 'guest_parent': parent,
              'scoped_component': lambda key, component: {'guest_visual_scope': True, 'guest_visual_editable': True}, 'json': json}
        fn = compile_function(save, ns)
        self.assertTrue(fn(('background', 'stars'), {'visual_defaults': {'motion_speed': 42}, 'name': 'DO NOT CHANGE HOST', 'enabled': False, 'keywords': ['DO NOT WRITE']}))
        self.assertEqual(calls, [('background', 'stars', {'motion_speed': 42})])
        self.assertEqual(self.manager.library_metadata_path.read_bytes(), self.host_metadata)

    def test_guest_details_initial_values_come_from_selected_occurrence(self):
        method = next(n for n in settings_class.body if isinstance(n, ast.FunctionDef) and n.name == '_settings_show_scene_package_details')
        scoped = next(n for n in method.body if isinstance(n, ast.FunctionDef) and n.name == 'scoped_component')
        item = {'scene_background_id': 'stars'}
        visual.store_queue_visual_values(self.manager, item, 'background', 'stars', {'motion_speed': 42})
        component = self.manager.get_background('stars')
        ns = {'self': types.SimpleNamespace(template_manager=self.manager), 'guest_details': True,
              'guest_parent': types.SimpleNamespace(_service_plan_visual_items=lambda role, component_id: [item] if component_id == 'stars' else []), 'queue_visual_values': visual.queue_visual_values}
        fn = compile_function(scoped, ns)
        result = fn(('background', 'stars'), component)
        self.assertTrue(result['guest_visual_editable'])
        self.assertEqual(result['visual_defaults']['motion_speed'], 42)
        self.assertEqual(component['visual_defaults']['motion_speed'], 81)
        ns['guest_parent'] = types.SimpleNamespace(_service_plan_visual_items=lambda *args: [])
        self.assertFalse(fn(('background', 'stars'), component)['guest_visual_editable'])

    def test_real_output_style_update_preserves_video_transport(self):
        OutputState = importlib.import_module(package.__name__ + '.state').OutputState
        output = OutputState()
        output._state.update({'announcement_playback_revision': 42,
                              'announcement_playback_state': 'playing',
                              'announcement_playback_position': 15.0,
                              'announcement_playback_updated_at': 1000.0})
        before = {key: value for key, value in output.snapshot().items() if key.startswith('announcement_playback_')}
        item = {'scene_background_id': 'stars'}
        visual.store_queue_visual_values(self.manager, item, 'background', 'stars', {'motion_speed': 42})
        style = visual.apply_queue_visual_settings(self.manager, item, {'background_id': 'stars', 'card_width': 82, 'card_height': 78})
        output.set_scene_style(style, {'id': 'stars'}, {'id': 'plain_panel'})
        after = output.snapshot()
        self.assertEqual({key: after[key] for key in before}, before)
        self.assertEqual(after['background_motion_speed'], 42)

    def guest_window(self, items, live=0):
        calls = []
        parent = types.SimpleNamespace(_is_guest_plan=lambda: True, queue=items, current_queue_index=live,
            template_manager=self.manager, workspace=types.SimpleNamespace(paths=types.SimpleNamespace(thumbnails=self.root/'thumbs')),
            _cancel_queue_thumbnail_job=lambda value: calls.append(('cancel', value)),
            _schedule_queue_thumbnail=lambda value: calls.append(('thumbnail', value)),
            _apply_scene_style=lambda kind, value: calls.append(('style', kind, value)),
            _current_output_settings_signature=lambda: 'new', _save_session=lambda: calls.append('session'),
            _refresh_queue_labels=lambda **kw: calls.append('labels'))
        find_node = next(n for n in main_class.body if isinstance(n, ast.FunctionDef) and n.name == '_service_plan_visual_items')
        update_node = next(n for n in main_class.body if isinstance(n, ast.FunctionDef) and n.name == '_update_service_plan_component_visual_settings')
        ns = {'queue_visual_values': visual.queue_visual_values, 'store_queue_visual_values': visual.store_queue_visual_values,
              'delete_occurrence_thumbnail': lambda *args: None}
        find = compile_function(find_node, ns)
        parent._service_plan_visual_items = types.MethodType(find, parent)
        update = compile_function(update_node, ns)
        return parent, calls, update

    def test_guest_package_updates_all_uses_without_queue_selection(self):
        first = {'type': 'bible', 'scene_background_id': 'stars'}
        second = {'type': 'hymn', 'scene_background_id': 'stars'}
        unrelated = {'type': 'bible', 'scene_background_id': 'cloud.tunnel'}
        for item in (first, second, unrelated):
            visual.capture_queue_visual_settings(self.manager, item)
        unchanged = copy.deepcopy(unrelated)
        parent, calls, update = self.guest_window([first, second, unrelated], live=1)
        # No queue_list or selection API is present on this window.
        update(parent, 'background', 'stars', {'motion_speed': 42})
        for item in (first, second):
            self.assertEqual(visual.queue_visual_values(self.manager, item, 'background', 'stars')['motion_speed'], 42)
        self.assertEqual(unrelated, unchanged)
        self.assertIn(('style', 'hymn', second), calls)
        self.assertEqual(calls.count('session'), 1)
        self.assertEqual(sum(isinstance(c, tuple) and c[0] == 'thumbnail' for c in calls), 2)
        self.assertEqual(self.manager.library_metadata_path.read_bytes(), self.host_metadata)
        calls.clear()
        update(parent, 'background', 'stars', {'motion_speed': 42})
        self.assertEqual(calls, [])

    def test_inactive_package_edits_do_not_take_or_change_live_item(self):
        stars = {'type': 'bible', 'scene_background_id': 'stars'}
        cloud = {'type': 'media', 'scene_background_id': 'cloud.tunnel'}
        parent, calls, update = self.guest_window([stars, cloud], live=1)
        update(parent, 'background', 'stars', {'motion_speed': 42})
        self.assertFalse(any(isinstance(c, tuple) and c[0] == 'style' for c in calls))
        self.assertEqual(self.manager.library_metadata_path.read_bytes(), self.host_metadata)

    def test_host_loaded_plan_details_and_save_preserve_guest_changes(self):
        original = {'type': 'bible', 'scene_background_id': 'stars'}
        visual.store_queue_visual_values(self.manager, original, 'background', 'stars', {'motion_speed': 42})
        # The saved Guest copy reopens in its originating Host workspace.
        loaded = json.loads(json.dumps(original))
        parent, calls, update = self.guest_window([loaded])
        parent._is_guest_plan = lambda: False
        method = next(n for n in settings_class.body if isinstance(n, ast.FunctionDef) and n.name == '_settings_show_scene_package_details')
        scoped = next(n for n in method.body if isinstance(n, ast.FunctionDef) and n.name == 'scoped_component')
        ns = {'self': types.SimpleNamespace(template_manager=self.manager), 'guest_details': False,
              'guest_parent': parent, 'queue_visual_values': visual.queue_visual_values}
        fn = compile_function(scoped, ns)
        component = self.manager.get_background('stars')
        details = fn(('background', 'stars'), component)
        self.assertTrue(details['service_plan_visual_scope'])
        self.assertEqual(details['visual_defaults']['motion_speed'], 42)
        style = visual.apply_queue_visual_settings(self.manager, loaded, {'background_id': 'stars', 'card_width': 82})
        self.assertEqual(style['background_motion_speed'], 42)
        update(parent, 'background', 'stars', {'motion_speed': 59})
        saved = copy.deepcopy(loaded)
        visual.capture_queue_visual_settings(self.manager, saved)
        reopened = json.loads(json.dumps(saved))
        self.assertEqual(visual.queue_visual_values(self.manager, reopened, 'background', 'stars')['motion_speed'], 59)
        self.assertEqual(self.manager.library_metadata_path.read_bytes(), self.host_metadata)
        self.assertIn(('style', 'bible', loaded), calls)

    def test_host_working_queue_without_snapshots_keeps_library_details(self):
        item = {'type': 'bible', 'scene_background_id': 'stars'}
        parent, calls, update = self.guest_window([item])
        parent._is_guest_plan = lambda: False
        method = next(n for n in settings_class.body if isinstance(n, ast.FunctionDef) and n.name == '_settings_show_scene_package_details')
        scoped = next(n for n in method.body if isinstance(n, ast.FunctionDef) and n.name == 'scoped_component')
        ns = {'self': types.SimpleNamespace(template_manager=self.manager), 'guest_details': False,
              'guest_parent': parent, 'queue_visual_values': visual.queue_visual_values}
        fn = compile_function(scoped, ns)
        component = self.manager.get_background('stars')
        self.assertEqual(fn(('background', 'stars'), component), component)
        self.assertEqual(parent._service_plan_visual_items('background', 'stars'), [])

    def test_host_mode_and_unused_visuals_are_protected(self):
        item = {'type': 'bible', 'scene_background_id': 'stars'}
        parent, calls, update = self.guest_window([item])
        with self.assertRaises(ValueError): update(parent, 'background', 'quiet.glow', {})
        self.assertEqual(calls, [])
        parent._is_guest_plan = lambda: False
        with self.assertRaises(ValueError): update(parent, 'background', 'stars', {})
        self.assertNotIn(visual.QUEUE_VISUAL_SETTINGS, item)
        self.assertEqual(self.manager.library_metadata_path.read_bytes(), self.host_metadata)

if __name__ == '__main__':
    unittest.main()
