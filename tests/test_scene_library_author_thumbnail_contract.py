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

    bundled_card = bundled / 'cards' / 'builtin_card'
    bundled_card.mkdir(parents=True)
    (bundled_card / 'style.css').write_text('.card {}\n', encoding='utf-8')
    (bundled_card / 'manifest.json').write_text(
        json.dumps({
            'format_version': 1,
            'package_type': 'card',
            'id': 'builtin_card',
            'name': 'Built In',
            'author': 'Chi Rho Studio',
            'stylesheet': 'style.css',
        }),
        encoding='utf-8',
    )

    installed_card = installed / 'cards' / 'user_card'
    installed_card.mkdir(parents=True)
    (installed_card / 'style.css').write_text('.card {}\n', encoding='utf-8')
    (installed_card / 'manifest.json').write_text(
        json.dumps({
            'format_version': 1,
            'package_type': 'card',
            'id': 'user_card',
            'name': 'User Card',
            'author': 'Original Author',
            'stylesheet': 'style.css',
        }),
        encoding='utf-8',
    )

    manager = TemplateManager(installed, bundled)
    updated = manager.update_component_author('card', 'user_card', 'Anytown Church')
    assert updated['author'] == 'Anytown Church'
    # Author override is workspace metadata; installed package manifest remains unchanged.
    assert json.loads((installed_card / 'manifest.json').read_text(encoding='utf-8'))['author'] == 'Original Author'

    # Keyword edits must preserve the independent author override.
    updated = manager.update_component_keywords('card', 'user_card', ['Christmas'])
    assert updated['author'] == 'Anytown Church'
    assert updated['keywords'] == ['Christmas']

    updated = manager.update_component_metadata(
        'card', 'user_card',
        name='Sunday Card',
        author='Media Team',
        description='Local description',
        keywords=['Advent', 'Cross'],
    )
    assert updated['name'] == 'Sunday Card'
    assert updated['author'] == 'Media Team'
    assert updated['description'] == 'Local description'
    assert updated['keywords'] == ['Advent', 'Cross']
    manifest = json.loads((installed_card / 'manifest.json').read_text(encoding='utf-8'))
    assert manifest['name'] == 'User Card'
    assert manifest['author'] == 'Original Author'

    source = root / 'Christmas 1.png'
    source.write_bytes(PNG)
    image = manager.import_scene_image(source, 'card_image', author='Imported By')
    image = manager.update_component_author('card_image', image['id'], '# Media Team')
    assert image['author'] == '# Media Team'
    image = manager.update_component_keywords('card_image', image['id'], ['Christmas'])
    assert image['author'] == '# Media Team'
    image = manager.update_component_metadata(
        'card_image', image['id'],
        name='Christmas Candle',
        author='Visual Team',
        description='Warm candle card',
        keywords=['Christmas', 'Candle'],
        enabled=False,
    )
    assert image['name'] == 'Christmas Candle'
    assert image['author'] == 'Visual Team'
    assert image['description'] == 'Warm candle card'
    assert image['keywords'] == ['Christmas', 'Candle']
    assert image['enabled'] is False

    reopened = TemplateManager(installed, bundled)
    assert reopened.get_card('user_card')['author'] == 'Media Team'
    assert reopened.get_card('user_card')['name'] == 'Sunday Card'
    assert reopened.get_card('user_card')['description'] == 'Local description'
    assert reopened.get_scene_image('card_image', image['id'])['author'] == 'Visual Team'
    assert reopened.get_scene_image('card_image', image['id'])['description'] == 'Warm candle card'
    assert reopened.get_scene_image('card_image', image['id'])['enabled'] is False

    try:
        reopened.update_component_author('card', 'builtin_card', 'Changed')
    except ValueError:
        pass
    else:
        raise AssertionError('Built-in author metadata must remain read-only')

    try:
        reopened.update_component_metadata('card', 'builtin_card', name='Changed')
    except ValueError:
        pass
    else:
        raise AssertionError('Built-in scene metadata must remain read-only')

source = Path('chi_rho_studio/main_window.py').read_text(encoding='utf-8')
assert 'SCENE_IMAGE_THUMBNAIL_SIZE = QSize(144, 90)' in source
assert 'class _SceneImageThumbnailToolTip(QObject):' in source
assert 'currentData(SCENE_IMAGE_PREVIEW_ROLE)' in source
assert 'index.column() == 1' in source
assert 'SCENE_IMAGE_PREVIEW_ROLE, str(component.get("image_path", ""))' in source
assert source.count('_install_scene_image_thumbnail_tooltip(') >= 6
assert source.count('_set_scene_image_combo_preview(') >= 4
assert 'self.author_entry = QLineEdit(str(self.component.get("author", "")))' in source
assert 'self.title_entry = QLineEdit(raw_title)' in source
assert 'self.description_entry = QLineEdit(raw_description)' in source
assert 'update_component_metadata(' in source
assert 'LIBRARY_PREVIOUS_RESULT' not in source
assert 'LIBRARY_NEXT_RESULT' not in source
assert 'navigation_callback' in source

print('Scene library author/thumbnail contract tests passed.')
