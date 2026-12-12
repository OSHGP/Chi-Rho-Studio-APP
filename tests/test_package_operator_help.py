"""Package-owned help follows live HTML, with bounded literal file access."""
import ast
import copy
import inspect
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QHelpEvent
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from chi_rho_studio.package_operator_help import (
    MAX_TOOLTIP_BYTES, MAX_TOOLTIP_CHARACTERS, MAX_TOOLTIP_LINES,
    PackageOperatorHelpController, PackageOperatorHelpReader, read_operator_tooltip,
)
from chi_rho_studio.main_window import MainWindow, _InfoToolButton
from chi_rho_studio import main_window
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.media_library import MediaLibrary
from chi_rho_studio.html_scene_artifact import build_html_scene_baked_tree
from chi_rho_studio.html_scene_bake import build_html_scene_bake_snapshot

APP = QApplication.instance() or QApplication([])


class OperatorHelpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.assets = Path(self.temp.name)/'assets'
        self.root = self.assets/'media/items/example'
        self.root.mkdir(parents=True)
        (self.root/'index.html').write_text('<html><body>Map</body></html>')
        self.reader = PackageOperatorHelpReader(self.assets)
        self.snapshot = dict(content_type='announcement', media_kind='html',
                             html_url='/user-assets/media/items/example/index.html')

    def write(self, payload, root=None):
        path = (root or self.root)/'tooltip.json'
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')

    def test_lines_text_newlines_and_blank_lines_preserve_package_language(self):
        for payload, expected in (
            ({'lines':['Wheel: zoom.', '', 'Drag: pan.\nDouble-click: zoom in.']},
             'Wheel: zoom.\n\nDrag: pan.\nDouble-click: zoom in.'),
            ({'text':'English instructions\r\nРусский текст\r下一行'}, 'English instructions\nРусский текст\n下一行'),
        ):
            self.write(payload)
            self.assertEqual(read_operator_tooltip(self.root), expected)

    def test_missing_malformed_or_oversized_optional_help_is_hidden(self):
        self.assertEqual(self.reader.text_for(self.snapshot), '')
        for payload in ([], {'lines':'text'}, {'lines':[1]}, {'text':None}, {},
                        {'text':'a','lines':['b']}, {'text':'a','translations':{}},
                        {'text':' \n'}, {'text':'a\x00b'},
                        {'text':'x'*(MAX_TOOLTIP_CHARACTERS+1)},
                        {'lines':['x']*(MAX_TOOLTIP_LINES+1)}):
            self.write(payload)
            self.assertEqual(self.reader.text_for(self.snapshot), '', repr(payload)[:60])
        for raw in (b'{bad json', b'\xff', b'x'*(MAX_TOOLTIP_BYTES+1)):
            (self.root/'tooltip.json').write_bytes(raw)
            self.assertEqual(self.reader.text_for(self.snapshot), '')

    def test_only_visible_html_enables_help(self):
        self.write({'text':'Wheel: zoom.'})
        self.assertEqual(self.reader.text_for(self.snapshot), 'Wheel: zoom.')
        for change in ({'idle':True}, {'blank':True}, {'transparent_blank':True},
                       {'content_type':'text'}, {'content_type':'bible'}, {'content_type':'hymn'},
                       {'media_kind':'video'}, {'media_kind':'image'},
                       {'html_url':'https://example.com/index.html'}):
            self.assertEqual(self.reader.text_for(dict(self.snapshot, **change)), '')
        self.assertEqual(self.reader.text_for(self.snapshot), 'Wheel: zoom.')

    def test_host_guest_and_item_switch_use_only_actual_output_url(self):
        self.write({'text':'Host help'})
        guest = self.assets/'guest/items/example'
        guest.mkdir(parents=True)
        (guest/'index.html').write_text('<html>Guest</html>')
        self.write({'text':'Guest help'}, guest)
        self.assertEqual(self.reader.text_for(self.snapshot), 'Host help')
        guest_snapshot = dict(self.snapshot, html_url='/user-assets/guest/items/example/index.html')
        self.assertEqual(self.reader.text_for(guest_snapshot), 'Guest help')
        (guest/'tooltip.json').unlink()
        self.assertEqual(self.reader.text_for(guest_snapshot), '')
        self.assertEqual(self.reader.text_for(self.snapshot), 'Host help')
        self.assertEqual(self.reader.text_for(dict(self.snapshot, html_url='/user-assets/media/items/missing/index.html')), '')

    def test_redirects_external_urls_and_traversal_are_not_followed(self):
        outside = Path(self.temp.name)/'outside.json'
        outside.write_text('{"text":"Private file"}')
        (self.root/'tooltip.json').symlink_to(outside)
        self.assertEqual(self.reader.text_for(self.snapshot), '')
        (self.root/'tooltip.json').unlink()
        self.write({'text':'Valid help'})
        for url in ('/user-assets/media/items/example/../example/index.html',
                    '/user-assets/media/items/example/%2e%2e/example/index.html',
                    '/user-assets/media/items/example/index.html?file=outside',
                    'file:///tmp/index.html', '/tmp/index.html'):
            self.assertEqual(self.reader.text_for(dict(self.snapshot, html_url=url)), '')
        linked = self.assets/'media/items/linked'
        linked.symlink_to(self.root, target_is_directory=True)
        self.assertEqual(self.reader.text_for(dict(self.snapshot, html_url='/user-assets/media/items/linked/index.html')), '')

    def test_reads_are_cached_and_file_replacement_updates_help(self):
        self.write({'text':'First help'})
        from chi_rho_studio import package_operator_help as module
        with patch.object(module, 'read_operator_tooltip', wraps=read_operator_tooltip) as read:
            for _ in range(10):
                self.assertEqual(self.reader.text_for(self.snapshot), 'First help')
            self.assertEqual(read.call_count, 1)
            replacement = self.root/'next.json'
            replacement.write_text('{"text":"Other help"}')
            replacement.replace(self.root/'tooltip.json')
            self.assertEqual(self.reader.text_for(self.snapshot), 'Other help')
            self.assertEqual(read.call_count, 2)

    def test_real_html_import_and_bake_carry_help_in_delivery_tree(self):
        archive = Path(self.temp.name)/'Map.zip'
        manifest = dict(schema='chi-rho-studio.scene', version=1, uses=[], controls=[],
                        package_id='example.map', package_version='1.0.0')
        instructions = {'lines':['Wheel: zoom.', 'Drag: pan.']}
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr('index.html', '<html><body>Map</body></html>')
            z.writestr('crs-scene.json', json.dumps(manifest))
            z.writestr('tooltip.json', json.dumps(instructions))
        library = MediaLibrary(self.assets/'library', url_prefix='library')
        record = library.import_html_package(archive, 'Map')
        source = library.source_path(record).parent
        self.assertEqual(read_operator_tooltip(source), 'Wheel: zoom.\nDrag: pan.')
        bake = build_html_scene_bake_snapshot(package_checksum_sha256=record['package_checksum_sha256'],
                                             entry_point='index.html')
        baked = self.assets/'guest/items/delivery'
        build_html_scene_baked_tree(source, bake, user_assets_dir=self.assets, artifact_root=baked)
        self.assertFalse((baked/'crs-scene.json').exists())
        self.assertEqual(json.loads((baked/'tooltip.json').read_text()), instructions)
        snapshot = dict(self.snapshot, html_url='/user-assets/guest/items/delivery/index.html')
        self.assertEqual(self.reader.text_for(snapshot), 'Wheel: zoom.\nDrag: pan.')


class OperatorHelpWidgetTests(unittest.TestCase):
    setUp = OperatorHelpTests.setUp
    write = OperatorHelpTests.write

    def test_production_preview_heading_places_info_immediately_after_the_label(self):
        # Execute the real heading construction before the CEF/video stage.
        # This verifies the integration site, not a separately recreated row.
        source = Path(inspect.getfile(MainWindow)).read_text()
        tree = ast.parse(source)
        cls = next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='MainWindow')
        function = copy.deepcopy(next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='_preview_panel'))
        end = next(i for i,n in enumerate(function.body) if isinstance(n,ast.Assign)
                   and any(isinstance(t,ast.Attribute) and t.attr=='package_operator_help' for t in n.targets))
        function.body = function.body[:end+1] + [ast.Return(value=ast.Tuple(
            elts=[ast.Name(id=name,ctx=ast.Load()) for name in ('outer','heading_group','heading_row')],
            ctx=ast.Load()))]
        namespace = dict(vars(main_window))
        exec(compile(ast.fix_missing_locations(ast.Module(body=[function],type_ignores=[])),
                     '<production Output heading>','exec'), namespace)
        root = Path(__file__).resolve().parents[1]
        self.write({'text':'English package instructions'})
        for locale in ('en-US', 'ru-RU'):
            for direction in (Qt.LayoutDirection.LeftToRight, Qt.LayoutDirection.RightToLeft):
                owner = SimpleNamespace(i18n=TranslationManager(root/'locales',locale), user_assets_dir=self.assets)
                outer, group, row = namespace['_preview_panel'](owner)
                self.addCleanup(outer.close)
                heading = row.itemAt(0).widget()
                button = owner.package_operator_help_button
                self.assertEqual(heading.text(), owner.i18n.tr('preview.title',''))
                self.assertIs(row.itemAt(1).widget(), button)
                self.assertIs(button.parent(), group)
                self.assertTrue(button.isHidden())
                outer.setLayoutDirection(direction)
                outer.resize(1000, 220)
                outer.show()
                for width in (900, 240, 180, 900):
                    for visible in (True, False, True):
                        with self.subTest(locale=locale, direction=direction, width=width, visible=visible):
                            owner.package_operator_help.refresh(self.snapshot if visible else dict(self.snapshot, idle=True))
                            group.setGeometry(0, 0, width, 140)
                            row.invalidate()
                            row.activate()
                            APP.processEvents()
                            self.assertEqual(button.isHidden(), not visible)
                            # Spare row width belongs after the help button,
                            # rather than expanding the label between text and icon.
                            self.assertLessEqual(heading.width(), heading.sizeHint().width())
                            if width == 900:
                                # Use QLabel's own one-line height: platform font
                                # metrics can differ from it by a pixel.
                                self.assertEqual(heading.heightForWidth(heading.width()),
                                                 heading.heightForWidth(900))
                            if visible:
                                if direction == Qt.LayoutDirection.LeftToRight:
                                    gap = button.x() - (heading.x()+heading.width())
                                else:
                                    gap = heading.x() - (button.x()+button.width())
                                self.assertEqual(gap, row.spacing())
                                self.assertEqual(button.accessibleDescription(), 'English package instructions')
                outer.close()

    def test_info_button_is_click_only_and_treats_authored_markup_literally(self):
        self.write({'text':'<b>Wheel & drag</b>\nРусский текст'})
        button = _InfoToolButton()
        self.addCleanup(button.close)
        controller = PackageOperatorHelpController(button, self.assets)
        controller.refresh(self.snapshot)
        self.assertFalse(button.isHidden())
        self.assertEqual(button.accessibleDescription(), '<b>Wheel & drag</b>\nРусский текст')
        self.assertIn('&lt;b&gt;Wheel &amp; drag&lt;/b&gt;', button.toolTip())
        with patch('chi_rho_studio.main_window.QToolTip.showText') as show:
            button.event(QHelpEvent(QEvent.Type.ToolTip, QPoint(1,1), QPoint(1,1)))
            show.assert_not_called()
            button.click()
            show.assert_called_once()
        controller.refresh(dict(self.snapshot, idle=True))
        self.assertTrue(button.isHidden())
        self.assertEqual(button.toolTip(), '')
        self.assertEqual(button.accessibleDescription(), '')

    def test_production_output_refresh_updates_help_before_other_content_returns(self):
        self.write({'text':'Map instructions'})
        button = _InfoToolButton()
        self.addCleanup(button.close)
        owner = SimpleNamespace(active_verse_label=QLabel(),
            _active_verse_details=lambda:(self.snapshot,[],0,''),
            _refresh_announcement_controls=lambda snapshot:None,
            _active_scroll_mode=lambda snapshot:'continuous',
            _refresh_obs_mapping_warning=lambda snapshot:None,
            _refresh_text_output_status=lambda snapshot:True,
            package_operator_help=PackageOperatorHelpController(button,self.assets))
        owner._refresh_queue_repair_notice = MainWindow._refresh_queue_repair_notice.__get__(owner)
        MainWindow._refresh_active_verse_label(owner)
        self.assertFalse(button.isHidden())
        self.snapshot['content_type']='text'
        MainWindow._refresh_active_verse_label(owner)
        self.assertTrue(button.isHidden())


if __name__=='__main__':
    unittest.main()
