"""Export the queue's visual dependencies, without unrelated library pools."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'
tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
method = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
              and node.name == '_service_plan_visual_resource_snapshot')
namespace = dict(Path=Path, copy=copy, hashlib=hashlib, json=json)
exec(compile(ast.Module(body=[method], type_ignores=[]), str(SOURCE), 'exec'), namespace)
snapshot = namespace[method.name]

class VisualScopeContract(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.images = {}
        for role, count in [('card', 50), ('background', 50)]:
            for n in range(count):
                image_id = f'{role}.{n}'
                path = root / f'{image_id}.png'; path.write_bytes(b'image')
                self.images[(role + '_image', image_id)] = dict(
                    id=image_id, image_path=str(path), name=image_id, enabled=True,
                    license='CC0-1.0', attribution='OSHGP', content_source='Chi Rho Studio',
                    collection_id='oshgp.collection', collection_version='1.0.1')
        self.pool_reads = []
        def pool(role, **kwargs):
            self.pool_reads.append(role)
            return [value for (kind, _), value in self.images.items() if kind == role]
        manager = SimpleNamespace(
            get_scene_image=lambda kind, image_id: self.images[(kind, image_id)],
            get_card=lambda image_id: {'built_in': True},
            get_background=lambda image_id: {'built_in': True},
            list_scene_images=pool)
        self.host = SimpleNamespace(template_manager=manager)
        self.presentation = {'scene_styles': {
            kind: dict(card_source='image', card_image_style='random',
                       background_source='image', background_image_style='random')
            for kind in ('bible', 'hymn', 'announcement')},
            'front_scene_image_selections': {'hymn': {
                'card_random': True, 'background_random': True,
                'card': 'card_image:card.49', 'background': 'background_image:background.49'}}}

    def test_exact_choices_exclude_pools_and_unused_tabs(self):
        queue = [dict(type='bible', scene_card_image_id='card.3',
                      scene_background_image_id='background.7')]
        result = snapshot(self.host, queue, self.presentation)
        self.assertEqual({x['id'] for x in result['images']}, {'card.3', 'background.7'})
        self.assertEqual(self.pool_reads, [])
        record = result['images'][0]['record']
        self.assertEqual(record['license'], 'CC0-1.0')
        self.assertEqual(record['attribution'], 'OSHGP')
        self.assertEqual(record['collection_id'], 'oshgp.collection')

    def test_repeated_ids_are_included_once(self):
        queue = [dict(type=kind, scene_card_image_id='card.3',
                      scene_background_image_id='background.7') for kind in ('bible', 'hymn', 'bible')]
        self.assertEqual(len(snapshot(self.host, queue, self.presentation)['images']), 2)

    def test_default_for_used_scene_only(self):
        self.presentation['scene_styles']['bible'].update(card_image_style='fixed', card_image_id='card.1',
            background_image_style='fixed', background_image_id='background.2')
        result = snapshot(self.host, [dict(type='bible')], self.presentation)
        self.assertEqual({x['id'] for x in result['images']}, {'card.1', 'background.2'})
        self.assertEqual(self.pool_reads, [])

    def test_queue_component_override_excludes_default_image(self):
        result = snapshot(self.host, [dict(type='hymn', scene_card_id='simple_frame',
                          scene_background_id='transparent')], self.presentation)
        self.assertEqual(result['images'], [])
        self.assertEqual(self.pool_reads, [])

    def test_presentation_fixed_image_is_included(self):
        self.presentation['presentation_appearance'] = dict(card_mode='fixed', card_source='image', card_image_id='card.4')
        result = snapshot(self.host, [dict(type='bible', scene_card_id='simple_frame',
                          scene_background_id='transparent')], self.presentation)
        self.assertEqual([x['id'] for x in result['images']], ['card.4'])

    def test_legacy_random_is_frozen_without_carrying_pool(self):
        original = [dict(type='bible', reference='Hebrews 7:26-8:8')]
        queue = copy.deepcopy(original)
        result = snapshot(self.host, queue, self.presentation)
        self.assertEqual(len(result['images']), 2)
        for role in ('card', 'background'):
            seed = '\x1f'.join([role + '_image', '', original[0]['reference'], '', '', ''])
            expected = int.from_bytes(hashlib.sha256(seed.encode()).digest()[:8], 'big') % 50
            self.assertEqual(queue[0][f'scene_{role}_image_id'], f'{role}.{expected}')
        self.assertNotIn('scene_card_image_id', original[0])

    def test_empty_queue_exports_no_operator_pool(self):
        self.assertEqual(snapshot(self.host, [], self.presentation)['images'], [])
        self.assertEqual(self.pool_reads, [])

if __name__ == '__main__': unittest.main()
