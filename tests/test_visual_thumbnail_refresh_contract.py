from __future__ import annotations

import ast
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chi_rho_studio.scene_visual_thumbnails import (
    mark_visual_thumbnail_cache_initialized,
    scene_visual_thumbnail_path,
)

MAIN = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
CLASS = next(node for node in MAIN.body if isinstance(node, ast.ClassDef) and any(isinstance(method, ast.FunctionDef) and method.name == '_initialize_scene_visual_thumbnail_cache' for method in node.body))
METHOD = next(method for method in CLASS.body if isinstance(method, ast.FunctionDef) and method.name == '_initialize_scene_visual_thumbnail_cache')


class VisualThumbnailRefreshContract(unittest.TestCase):
    components = [
        {'package_type': 'background', 'id': 'gradient'},
        {'package_type': 'card', 'id': 'soft_glass'},
        {'package_type': 'card', 'id': 'frosted_glass'},
    ]

    def run_initializer(self, root):
        namespace = dict(scene_visual_thumbnail_path=scene_visual_thumbnail_path)
        exec(compile(ast.Module(body=[METHOD], type_ignores=[]), str(ROOT / 'chi_rho_studio/main_window.py'), 'exec'), namespace)
        scheduled = []; finished = []
        harness = SimpleNamespace(
            workspace=SimpleNamespace(paths=SimpleNamespace(thumbnails=root)),
            template_manager=SimpleNamespace(
                list_backgrounds=lambda: self.components[:1],
                list_cards=lambda: self.components[1:],
            ),
            _schedule_scene_visual_thumbnail=lambda component: scheduled.append(component['id']),
            _maybe_finish_scene_visual_thumbnail_cache=lambda: finished.append(True),
        )
        namespace['_initialize_scene_visual_thumbnail_cache'](harness)
        self.assertEqual(finished, [True])
        return scheduled

    def write_thumbnails(self, root, components, *, legacy=False):
        paths = []
        for component in components:
            path = scene_visual_thumbnail_path(root, component['package_type'], component['id'])
            if legacy:
                path = root / 'visuals' / 'v9' / path.parent.name / path.name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'existing thumbnail')
            paths.append(path)
        return paths

    def test_completed_marker_does_not_hide_new_visual(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_thumbnails(root, self.components[:-1])
            mark_visual_thumbnail_cache_initialized(root)
            self.assertEqual(self.run_initializer(root), ['frosted_glass'])

    def test_complete_cache_preserves_all_existing_thumbnails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = self.write_thumbnails(root, self.components)
            self.assertEqual(self.run_initializer(root), [])
            self.assertTrue(all(path.read_bytes() == b'existing thumbnail' for path in paths))

    def test_legacy_background_and_card_thumbnails_are_recaptured_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            legacy = self.write_thumbnails(root, self.components, legacy=True)
            marker = root / 'visuals' / 'v9' / '.initialized.json'
            marker.write_text('{"version": 9}', encoding='utf-8')
            self.assertEqual(self.run_initializer(root), ['gradient', 'soft_glass', 'frosted_glass'])
            self.write_thumbnails(root, self.components)
            self.assertEqual(self.run_initializer(root), [])
            self.assertTrue(all(path.exists() for path in legacy))

    def test_missing_thumbnails_are_retried_on_next_startup(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.run_initializer(Path(directory)), ['gradient', 'soft_glass', 'frosted_glass'])


if __name__ == '__main__':
    unittest.main()
