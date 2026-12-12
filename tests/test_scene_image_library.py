from pathlib import Path
import tempfile

from chi_rho_studio.template_manager import TemplateManager

# 1x1 PNG
PNG = bytes.fromhex(
    '89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489'
    '0000000d49444154789c6360000000020001e221bc330000000049454e44ae426082'
)

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    installed = root / 'installed'
    bundled = root / 'bundled'
    source = root / 'Table Top.png'
    source.write_bytes(PNG)

    manager = TemplateManager(installed, bundled)
    item = manager.import_scene_image(source, 'card_image', author='Anywhere Church')
    assert item['name'] == 'Table Top'
    assert item['author'] == 'Anywhere Church'
    assert item['enabled'] is True
    assert item['order'] == 1
    assert Path(item['image_path']).is_file()

    listed = manager.list_scene_images('card_image', enabled_only=True)
    assert [entry['id'] for entry in listed] == [item['id']]

    second_source = root / 'Parchment.png'
    second_source.write_bytes(PNG)
    second = manager.import_scene_image(second_source, 'card_image', author='Anywhere Church')
    background_source = root / 'Clouds.png'
    background_source.write_bytes(PNG)
    background = manager.import_scene_image(background_source, 'background_image')
    assert second['order'] == 2
    assert background['order'] == 1  # Background Images have their own sequence.

    manager.update_scene_image('card_image', second['id'], order=1, name='Sunday Parchment')
    reordered = manager.list_scene_images('card_image')
    assert [entry['order'] for entry in reordered] == [1, 2]
    assert reordered[0]['id'] == second['id']
    assert reordered[0]['name'] == 'Sunday Parchment'
    assert reordered[1]['id'] == item['id']

    manager.update_scene_image('card_image', item['id'], order=1, enabled=False)
    reordered = manager.list_scene_images('card_image')
    assert [entry['order'] for entry in reordered] == [1, 2]
    assert reordered[0]['id'] == item['id']
    assert reordered[0]['enabled'] is False
    assert [entry['id'] for entry in manager.list_scene_images('card_image', enabled_only=True)] == [second['id']]

    assert manager.scene_image_url('card_image', second['id']).startswith('/component-assets/installed/')

    manager.remove_scene_image('card_image', item['id'])
    assert manager.list_scene_images('card_image')[0]['order'] == 1
    manager.remove_scene_image('card_image', second['id'])
    assert manager.list_scene_images('card_image') == []

print('Scene image library tests passed.')
