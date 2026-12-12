"""An editable package remains visible while it has no published preset."""

from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

from chi_rho_studio.named_bakes import NamedBakeLibraryMixin
from chi_rho_studio.settings_bake_status import BakeStatusRequest, evaluate_bake_status


class _Library(NamedBakeLibraryMixin):
    def __init__(self, sources, presentation):
        self.sources = sources
        self.presentation = presentation

    def list_items(self):
        return self.sources

    def list_presentation_items(self):
        return self.presentation

    def named_owner(self, media_id):
        return self.sources[0] if media_id == 'revision' else None


class UnbakedVisibilityTests(unittest.TestCase):
    def test_unbaked_source_without_saved_presets_remains_in_media_tab(self):
        source = {'id': 'scene', 'title': 'Prayer', 'crs_scene_manifest': {}}
        library = _Library([source], [{'id': 'ordinary', 'title': 'Video'},
                                      {'id': 'revision', 'title': 'Old bake'}])
        self.assertEqual([row['id'] for row in library.list_front_media_items()],
                         ['scene', 'ordinary'])
        source['crs_named_bakes'] = []
        self.assertEqual([row['id'] for row in library.list_front_media_items()],
                         ['scene', 'ordinary'])

    def test_all_unbaked_presets_report_not_baked(self):
        def request(status):
            return BakeStatusRequest(status, Path('.'), {'id': status}, None, {})

        fake_publish = ModuleType('chi_rho_studio.html_scene_publish')
        fake_publish.html_scene_bake_status = lambda _library, media_id, **_context: media_id
        parent = BakeStatusRequest('scene', Path('.'), {'id': 'scene'}, None, {},
                                   (request('unbaked'), request('unbaked')))
        with patch.dict(sys.modules, {'chi_rho_studio.html_scene_publish': fake_publish}):
            self.assertEqual(evaluate_bake_status(parent), 'unbaked')
            mixed = BakeStatusRequest('scene', Path('.'), parent.logical, None, {},
                                      (request('current'), request('unbaked')))
            self.assertEqual(evaluate_bake_status(mixed), 'stale')
            empty = BakeStatusRequest('scene', Path('.'), parent.logical, None, {})
            fake_publish.html_scene_bake_status = lambda *_args, **_kwargs: 'unbaked'
            self.assertEqual(evaluate_bake_status(empty), 'unbaked')


if __name__ == '__main__':
    unittest.main()
