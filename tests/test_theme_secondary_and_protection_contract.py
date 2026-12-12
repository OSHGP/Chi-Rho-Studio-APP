from __future__ import annotations

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chi_rho_studio.theme_data import DEFAULT_THEMES, merged_theme_library, normalize_theme
from chi_rho_studio.html_scene_manifest import load_html_scene_manifest, resolve_html_scene_theme_uses
from chi_rho_studio.html_scene_bake import assemble_html_scene_bake, normalize_html_scene_bake
from chi_rho_studio.html_scene_state import build_html_scene_state
from chi_rho_studio.html_scene_artifact import build_html_scene_baked_entry


class ThemeSecondaryAndProtectionTests(unittest.TestCase):
    def test_secondary_normalization_and_custom_roundtrip(self):
        theme = normalize_theme({'id': 'custom', 'accent': '#123456', 'accent_secondary': '#abcdef'})
        self.assertEqual(theme['accent_secondary'], '#ABCDEF')
        self.assertFalse(theme['built_in'])
        for value in (None, 'invalid'):
            candidate = {'id': 'custom', 'accent': '#123456'}
            if value is not None:
                candidate['accent_secondary'] = value
            self.assertEqual(normalize_theme(candidate)['accent_secondary'], '#123456')
        restored = merged_theme_library(json.loads(json.dumps({'custom': theme})))
        self.assertEqual(restored['custom'], theme)

    def test_saved_overrides_cannot_replace_stock_themes(self):
        saved = {key: copy.deepcopy(value) for key, value in DEFAULT_THEMES.items()}
        saved['sanctuary'].update(accent='#112233', built_in=False)
        saved['sanctuary_custom'] = normalize_theme({'id': 'sanctuary_custom', 'name': 'Existing copy', 'accent': '#445566'})
        library = merged_theme_library(saved)
        self.assertEqual(library['sanctuary'], normalize_theme(DEFAULT_THEMES['sanctuary']))
        self.assertEqual(library['sanctuary_custom']['name'], 'Existing copy')
        self.assertEqual(library['sanctuary_custom_2']['accent'], '#112233')
        self.assertFalse(library['sanctuary_custom_2']['built_in'])
        self.assertEqual(merged_theme_library(json.loads(json.dumps(library))), library)
        # Older unmodified stock themes do not become spurious custom copies.
        older = copy.deepcopy(DEFAULT_THEMES['sanctuary'])
        del older['accent_secondary']
        self.assertEqual(set(merged_theme_library({'sanctuary': older})), set(DEFAULT_THEMES))

    def test_contrast_presets(self):
        def luminance(color):
            rgb = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
            linear = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in rgb]
            return sum(c * weight for c, weight in zip(linear, (.2126, .7152, .0722)))
        def contrast(a, b):
            lo, hi = sorted((luminance(a), luminance(b)))
            return (hi + .05) / (lo + .05)
        for theme_id in ('high_contrast_dark', 'high_contrast_light'):
            theme = DEFAULT_THEMES[theme_id]
            self.assertTrue(theme['built_in'])
            for surface in ('background', 'background_alt', 'card_background'):
                for text in ('text_primary', 'text_secondary', 'accent', 'accent_secondary'):
                    self.assertGreaterEqual(contrast(theme[surface], theme[text]), 7)
            for accent in ('accent', 'accent_secondary'):
                self.assertGreaterEqual(max(contrast(theme[accent], '#FFFFFF'), contrast(theme[accent], '#000000')), 7)

    def test_secondary_is_captured_in_global_and_slide_bakes(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = {'schema': 'chi-rho-studio.scene', 'version': 1,
                      'uses': ['theme.accent', 'theme.accent_secondary'],
                      'controls': [{'id': 'slides', 'type': 'repeatable', 'label': 'Slides',
                                    'controls': [{'id': 'slide_theme', 'type': 'theme_override', 'label': 'Theme',
                                                  'allow_crs_themes': True, 'default': 'inherit'}]}]}
            (root / 'crs-scene.json').write_text(json.dumps(source))
            manifest = load_html_scene_manifest(root)
            global_theme = normalize_theme({'id': 'global', 'accent': '#B4E5FA', 'accent_secondary': '#8FD5F5'})
            custom = normalize_theme({'id': 'custom', 'accent': '#FFFFFF', 'accent_secondary': '#000080'})
            record = {'kind': 'html', 'crs_scene_manifest': manifest,
                      'crs_scene_values': {'slides': [{'slide_theme': 'crs:custom'}]},
                      'package_checksum_sha256': 'a' * 64, 'source': {'entry_point': 'index.html'}}
            snapshot = assemble_html_scene_bake(record, effective_theme=global_theme, theme_profiles={'custom': custom})
            self.assertEqual(snapshot['resolved_uses']['theme.accent_secondary'], '#8FD5F5')
            self.assertEqual(snapshot['resolved_theme_overrides']['slides.slide_theme'][0]['theme.accent_secondary'], '#000080')
            global_theme['accent_secondary'] = '#FF0000'
            custom['accent_secondary'] = '#FF0000'
            restored = normalize_html_scene_bake(json.loads(json.dumps(snapshot)))
            state = build_html_scene_state(controls=restored['controls'], resolved_uses=restored['resolved_uses'], resolved_theme_overrides=restored['resolved_theme_overrides'])
            baked = build_html_scene_baked_entry('<html><body></body></html>', restored)
            self.assertEqual(state['resolved_uses']['theme.accent_secondary'], '#8FD5F5')
            self.assertIn('#000080', baked)
            self.assertEqual(resolve_html_scene_theme_uses({'uses': ['theme.accent']}, custom), {'theme.accent': '#FFFFFF'})


if __name__ == '__main__':
    unittest.main()
