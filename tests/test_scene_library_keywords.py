from pathlib import Path
import json
import tempfile

from chi_rho_studio.template_manager import TemplateManager

PNG = bytes.fromhex(
    '89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489'
    '0000000d49444154789c6360000000020001e221bc330000000049454e44ae426082'
)

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    installed = root / 'installed'
    bundled = root / 'bundled'
    card_dir = bundled / 'cards' / 'simple_frame'
    card_dir.mkdir(parents=True)
    (card_dir / 'style.css').write_text('.card { color: var(--crs-text-primary); }\n', encoding='utf-8')
    (card_dir / 'manifest.json').write_text(
        json.dumps({
            'format_version': 1,
            'package_type': 'card',
            'id': 'simple_frame',
            'name': 'Simple Frame',
            'author': 'Chi Rho Studio',
            'stylesheet': 'style.css',
            'keywords': ['Traditional', 'Bible', 'traditional'],
        }),
        encoding='utf-8',
    )

    manager = TemplateManager(installed, bundled)
    card = manager.get_card('simple_frame')
    assert card['keywords'] == ['Traditional', 'Bible']

    # Library keyword edits are workspace metadata, so protected bundled items
    # can be tagged without changing their package manifest.
    updated = manager.update_component_keywords(
        'card', 'simple_frame', ['Christmas', 'Cross', 'christmas', ' Jesus ']
    )
    assert updated['keywords'] == ['Christmas', 'Cross', 'Jesus']
    assert json.loads((card_dir / 'manifest.json').read_text(encoding='utf-8'))['keywords'][0] == 'Traditional'

    source = root / 'Table Top.png'
    source.write_bytes(PNG)
    image = manager.import_scene_image(source, 'card_image')
    assert image.get('keywords', []) == []
    image = manager.update_component_keywords(
        'card_image', image['id'], 'Christmas, Jesus, Cross, jesus'
    )
    assert image['keywords'] == ['Christmas', 'Jesus', 'Cross']

    # Metadata persists across a fresh manager instance.
    reopened = TemplateManager(installed, bundled)
    assert reopened.get_card('simple_frame')['keywords'] == ['Christmas', 'Cross', 'Jesus']
    assert reopened.get_scene_image('card_image', image['id'])['keywords'] == ['Christmas', 'Jesus', 'Cross']

    # Removing an image removes its local keyword metadata too.
    reopened.remove_scene_image('card_image', image['id'])
    metadata = json.loads(reopened.library_metadata_path.read_text(encoding='utf-8'))
    assert f"card_image:{image['id']}" not in metadata['items']

print('Scene library keyword tests passed.')
