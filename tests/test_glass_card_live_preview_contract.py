from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAIN = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
CLASS = next(n for n in MAIN.body if isinstance(n, ast.ClassDef) and any(isinstance(m, ast.FunctionDef) and m.name == '_build_card_visual_defaults' for m in n.body))
METHOD = next(m for m in CLASS.body if isinstance(m, ast.FunctionDef) and m.name == '_build_live_preview')


class GlassCardLivePreviewContract(unittest.TestCase):
    def build(self, package_type, capabilities, services=True):
        cached = []; inserted = []; scheduled = []
        class Panel:
            def __init__(self, *args, **kwargs):
                self._state_provider = None
            def _ensure_preview(self):
                pass
        namespace = dict(
            AppearancePreviewPanel=Panel,
            scene_visual_is_animated=lambda component: component.get('capabilities', {}).get('animation', False),
            Qt=SimpleNamespace(AlignmentFlag=SimpleNamespace(AlignHCenter=1)),
            QTimer=SimpleNamespace(singleShot=lambda delay, callback: scheduled.append(callback)),
        )
        exec(compile(ast.Module(body=[METHOD], type_ignores=[]), 'Production live preview routing', 'exec', flags=__import__('__future__').annotations.compiler_flag), namespace)
        harness = SimpleNamespace(
            component={'package_type': package_type, 'capabilities': capabilities},
            _build_cached_visual_preview=lambda layout: cached.append(True),
            _preview_server=object() if services else None,
            _preview_cef_manager=object() if services else None,
            _preview_state_provider=object() if services else None,
            _live_preview_state=lambda: {'visual_preview_card_reference': True, 'card_blur': 0},
            translator=object(), live_preview_panel=None,
        )
        layout = SimpleNamespace(insertWidget=lambda *args: inserted.append(args[1]))
        namespace['_build_live_preview'](harness, layout)
        return harness, cached, inserted, scheduled

    def test_glass_controls_use_live_preview_and_current_unsaved_state(self):
        for capabilities in ({'blur': True}, {'frost': True}, {'blur': True, 'frost': True}, {'ice_coverage': True}):
            harness, cached, inserted, scheduled = self.build('card', capabilities)
            self.assertEqual(cached, [])
            self.assertEqual(inserted, [harness.live_preview_panel])
            self.assertEqual(len(scheduled), 1)
            self.assertEqual(harness.live_preview_panel._state_provider('')['card_blur'], 0)
            self.assertTrue(harness.live_preview_panel._state_provider('')['visual_preview_card_reference'])

    def test_ordinary_card_and_static_background_use_cached_preview(self):
        for kind in ('card', 'background'):
            harness, cached, inserted, scheduled = self.build(kind, {})
            self.assertEqual(cached, [True])
            self.assertIsNone(harness.live_preview_panel)
            self.assertEqual(inserted, [])
            self.assertEqual(scheduled, [])

    def test_glass_card_falls_back_to_cache_when_preview_services_are_missing(self):
        harness, cached, inserted, scheduled = self.build('card', {'blur': True}, services=False)
        self.assertEqual(cached, [True])
        self.assertIsNone(harness.live_preview_panel)
        self.assertEqual(inserted, [])


if __name__ == '__main__':
    unittest.main()
