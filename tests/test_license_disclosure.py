from pathlib import Path
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'license_disclosure', ROOT / 'chi_rho_studio/license_disclosure.py'
)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)


class LicenseDisclosureTests(unittest.TestCase):
    def _index(self, directory, documents):
        directory.mkdir(parents=True, exist_ok=True)
        entries = []
        for name, original in documents:
            entries.append({'path': name, 'sha256': hashlib.sha256(original.read_bytes()).hexdigest()})
        (directory / 'SHARED_DOCUMENTS.json').write_text(
            json.dumps({'schema': 1, 'documents': entries}), encoding='utf-8')

    def test_frozen_layout_reads_only_bundled_software_documents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            internal = root / '_internal'
            internal.mkdir()
            (internal / 'LICENSE').write_text('MPL 2.0', encoding='utf-8')
            (root / 'THIRD_PARTY_NOTICES.md').write_text('Qt and Chromium', encoding='utf-8')
            (root / 'third_party_licenses').mkdir()
            notices, folder = module.software_notices(internal)
            self.assertEqual([n.title for n in notices],
                             ['Chi Rho Studio -- MPL-2.0', 'Third-party notices'])
            self.assertEqual(folder, root / 'third_party_licenses')
            self.assertEqual(module.notice_text(notices[1]), 'Qt and Chromium')

    def test_source_layout_discloses_repository_materials_without_runtime_claim(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'LICENSE').write_text('MPL', encoding='utf-8')
            (root / 'LICENSE-SCOPE.md').write_text('Scope', encoding='utf-8')
            (root / 'THIRD_PARTY_NOTICES.md').write_text('Generated Windows notice', encoding='utf-8')
            cef = root / 'cef_custom_html_runtime'
            cef.mkdir()
            (cef / 'LICENSE-CEF.txt').write_text('CEF source terms', encoding='utf-8')
            licenses = root / 'packaging' / 'release_licenses'
            (licenses / 'Qt').mkdir(parents=True)
            (licenses / 'Qt' / 'LGPL-3.0-only.txt').write_text('Qt terms', encoding='utf-8')
            (licenses / 'SOURCE_AND_REPLACEMENT.md').write_text('Source template', encoding='utf-8')
            self._index(licenses, [('Qt/LGPL-3.0-only.txt', licenses / 'Qt' / 'LGPL-3.0-only.txt')])
            notices, folder = module.software_notices(root)
            self.assertEqual(folder, licenses)
            self.assertEqual([notice.title for notice in notices], [
                'Chi Rho Studio -- MPL-2.0', 'APP license scope',
                'Source and library replacement (Windows packaging template)',
                'Qt/LGPL-3.0-only.txt',
            ])
            self.assertEqual(module.notice_text(notices[-1]), 'Qt terms')
            self.assertNotIn('Generated Windows notice',
                             '\n'.join(module.notice_text(notice) for notice in notices))

    def test_portable_documents_are_independent_and_omit_source_only_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            internal = root / '_internal'
            internal.mkdir()
            (internal / 'LICENSE-SCOPE.md').write_text('Scope', encoding='utf-8')
            cef = root / 'cef_custom_html_runtime' / 'stage-windows'
            cef.mkdir(parents=True)
            (cef / 'LICENSE.txt').write_text('CEF runtime terms', encoding='utf-8')
            licenses = root / 'third_party_licenses'
            (licenses / 'Qt').mkdir(parents=True)
            (licenses / 'Qt' / 'LICENSE.txt').write_text('Qt collected terms', encoding='utf-8')
            (root / 'SOURCE_AND_REPLACEMENT.md').write_text('Portable instructions', encoding='utf-8')
            (root / 'packaging' / 'release_licenses').mkdir(parents=True)
            (root / 'packaging' / 'release_licenses' / 'SOURCE_AND_REPLACEMENT.md').write_text(
                'Source-only template', encoding='utf-8')
            notices, folder = module.software_notices(internal)
            self.assertEqual(folder, licenses)
            self.assertEqual([notice.title for notice in notices], [
                'APP license scope', 'Source and library replacement', 'CEF runtime',
                'Qt/LICENSE.txt',
            ])
            self.assertEqual(module.notice_text(notices[2]), 'CEF runtime terms')
            self.assertEqual(module.notice_text(notices[1]), 'Portable instructions')

    def test_license_document_allowlist_and_size_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            licenses = root / 'packaging' / 'release_licenses'
            licenses.mkdir(parents=True)
            for name in ('LICENSE.exe', 'LICENSE.html', 'COPYING.bin', 'NOTICE.pdf'):
                (licenses / name).write_text('Unsupported', encoding='utf-8')
            (licenses / 'LICENSE').write_text('Conventional terms', encoding='utf-8')
            (licenses / 'NOTICE.txt').write_text('Readable notice', encoding='utf-8')
            (licenses / 'oversized.txt').write_bytes(b'x' * (module.MAX_NOTICE_BYTES + 1))
            (licenses / 'credits.html.gz').write_bytes(b'compressed')
            self._index(licenses, [('LICENSE', licenses / 'LICENSE'),
                                   ('NOTICE.txt', licenses / 'NOTICE.txt'),
                                   ('oversized.txt', licenses / 'oversized.txt'),
                                   ('LICENSE.exe', licenses / 'LICENSE.exe'),
                                   ('LICENSE.html', licenses / 'LICENSE.html')])
            notices, folder = module.software_notices(root)
            self.assertEqual(folder, licenses)
            self.assertEqual([notice.title for notice in notices], ['LICENSE', 'NOTICE.txt'])
            self.assertEqual(module.notice_text(notices[0]), 'Conventional terms')

    def test_license_directory_does_not_follow_linked_children(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            licenses = root / 'packaging' / 'release_licenses'
            licenses.mkdir(parents=True)
            outside = root / 'private'
            outside.mkdir()
            (outside / 'LICENSE.txt').write_text('Private', encoding='utf-8')
            (licenses / 'linked').symlink_to(outside, target_is_directory=True)
            (licenses / 'linked-file.txt').symlink_to(outside / 'LICENSE.txt')
            self._index(licenses, [('linked-file.txt', licenses / 'linked-file.txt')])
            notices, folder = module.software_notices(root)
            self.assertEqual(folder, licenses)
            self.assertEqual(notices, [])

    def test_shared_documents_match_in_source_and_portable_and_remain_original(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shared = root / 'packaging' / 'release_licenses'
            (shared / 'FFmpeg').mkdir(parents=True)
            original = shared / 'FFmpeg' / 'COPYING.LGPLv2.1'
            original.write_bytes(b'Original LGPL\n')
            self._index(shared, [('FFmpeg/COPYING.LGPLv2.1', original)])
            source, _ = module.software_notices(root)
            internal = root / '_internal'
            copied = internal / 'project_licenses' / 'FFmpeg'
            copied.mkdir(parents=True)
            (copied / original.name).write_bytes(original.read_bytes())
            self._index(copied.parent, [('FFmpeg/COPYING.LGPLv2.1', copied / original.name)])
            portable, _ = module.software_notices(internal)
            self.assertEqual([n.title for n in source], [n.title for n in portable])
            self.assertEqual([n.title for n in source], ['FFmpeg/COPYING.LGPLv2.1'])
            self.assertEqual(source[0].path.read_bytes(), portable[0].path.read_bytes())
            self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(),
                             hashlib.sha256(portable[0].path.read_bytes()).hexdigest())

    def test_church_materials_original_is_discovered_and_hash_checked_in_both_layouts(self):
        name = 'examples/MATERIALS-PERMISSIONS.md'
        original = ROOT / name
        source, _ = module.software_notices(ROOT)
        self.assertIn(module.Notice(name, original), source)
        with tempfile.TemporaryDirectory() as directory:
            internal = Path(directory) / '_internal'
            shared = internal / 'project_licenses'
            packaged = shared / name
            packaged.parent.mkdir(parents=True)
            index = ROOT / 'packaging/release_licenses/SHARED_DOCUMENTS.json'
            (shared / index.name).write_bytes(index.read_bytes())
            packaged.write_bytes(original.read_bytes())
            portable, _ = module.software_notices(internal)
            self.assertIn(module.Notice(name, packaged), portable)
            packaged.write_bytes(original.read_bytes() + b'changed')
            portable, _ = module.software_notices(internal)
            self.assertNotIn(module.Notice(name, packaged), portable)

    def test_full_shared_inventory_is_visible_in_source_and_frozen_layouts(self):
        shared = ROOT / 'packaging/release_licenses'
        index = shared / 'SHARED_DOCUMENTS.json'
        entries = json.loads(index.read_text(encoding='utf-8'))['documents']
        names = {entry['path'] for entry in entries}
        self.assertEqual(len(names), 25)
        source, _ = module.software_notices(ROOT)
        source_docs = {notice.title: notice for notice in source if notice.title in names}
        self.assertEqual(set(source_docs), names)
        with tempfile.TemporaryDirectory() as directory:
            internal = Path(directory) / '_internal'
            packaged = internal / 'project_licenses'
            packaged.mkdir(parents=True)
            (packaged / index.name).write_bytes(index.read_bytes())
            for entry in entries:
                destination = packaged / entry['path']
                destination.parent.mkdir(parents=True, exist_ok=True)
                original = ROOT / entry['source'] if 'source' in entry else shared / entry['path']
                destination.write_bytes(original.read_bytes())
            portable, _ = module.software_notices(internal)
            portable_docs = {notice.title: notice for notice in portable if notice.title in names}
            self.assertEqual(set(portable_docs), names)
            for name in names:
                with self.subTest(name=name):
                    self.assertEqual(source_docs[name].path.read_bytes(),
                                     portable_docs[name].path.read_bytes())
                    self.assertEqual(module.notice_text(source_docs[name]),
                                     module.notice_text(portable_docs[name]))

    def test_missing_shared_document_does_not_hide_other_documents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shared = root / 'packaging' / 'release_licenses'
            shared.mkdir(parents=True)
            first, second = shared / 'first.txt', shared / 'second.txt'
            first.write_text('one', encoding='utf-8')
            second.write_text('two', encoding='utf-8')
            self._index(shared, [('first.txt', first), ('second.txt', second)])
            first.unlink()
            (shared / 'unlisted.txt').write_text('unlisted', encoding='utf-8')
            self.assertEqual([n.title for n in module.software_notices(root)[0]], ['second.txt'])

    def test_invalid_shared_index_does_not_hide_independent_documents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shared = root / 'packaging/release_licenses'
            shared.mkdir(parents=True)
            (shared / 'SHARED_DOCUMENTS.json').write_text('[]', encoding='utf-8')
            (root / 'LICENSE').write_text('MPL', encoding='utf-8')
            (root / 'LICENSE-SCOPE.md').write_text('Scope', encoding='utf-8')
            (shared / 'SOURCE_AND_REPLACEMENT.md').write_text('Template', encoding='utf-8')
            notices, _ = module.software_notices(root)
            self.assertEqual([n.title for n in notices], [
                'Chi Rho Studio -- MPL-2.0', 'APP license scope',
                'Source and library replacement (Windows packaging template)',
            ])

    def test_portable_instructions_and_same_named_different_distribution_document(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            internal = root / '_internal'
            shared = internal / 'project_licenses' / 'Qt'
            shared.mkdir(parents=True)
            original = shared / 'LICENSE.txt'
            original.write_text('Original Qt acknowledgment', encoding='utf-8')
            self._index(shared.parent, [('Qt/LICENSE.txt', original)])
            distribution = root / 'third_party_licenses' / 'Qt'
            distribution.mkdir(parents=True)
            collected = distribution / 'LICENSE.txt'
            collected.write_text('Version-matched Qt terms', encoding='utf-8')
            (root / 'SOURCE_AND_REPLACEMENT.md').write_text('Actual portable instructions', encoding='utf-8')
            notices, _ = module.software_notices(internal)
            self.assertEqual([n.title for n in notices], [
                'Source and library replacement', 'Qt/LICENSE.txt',
                'Third-party notices / Qt/LICENSE.txt',
            ])
            self.assertEqual([module.notice_text(n) for n in notices], [
                'Actual portable instructions', 'Original Qt acknowledgment',
                'Version-matched Qt terms',
            ])
            self.assertEqual(notices[-1].path, collected)

    def test_only_original_packages_with_root_documents_are_listed_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            card = root / 'component_packages' / 'installed' / 'cards' / 'example'
            card.mkdir(parents=True)
            (card / 'README.md').write_text('Card help', encoding='utf-8')
            (card / 'LiCeNsE.MD').write_text('Card terms', encoding='utf-8')
            (card / 'nOtIcE.Md').write_text('Image credit', encoding='utf-8')
            other_card = card.parent / 'readme-only'
            other_card.mkdir()
            (other_card / 'README.md').write_text('Card help only', encoding='utf-8')
            nested = other_card / 'nested'
            nested.mkdir()
            (nested / 'NOTICE.md').write_text('Nested credit', encoding='utf-8')

            media = root / 'media'
            source = media / 'items' / 'scene-one'
            source.mkdir(parents=True)
            (source / 'README.md').write_text('Scene help', encoding='utf-8')
            (source / 'notice.MD').write_text('Scene credit', encoding='utf-8')
            baked = media / 'items' / 'scene-view'
            baked.mkdir(parents=True)
            (baked / 'NOTICE.md').write_text('Copied credit', encoding='utf-8')
            readme_only = media / 'items' / 'scene-help'
            readme_only.mkdir()
            (readme_only / 'README.md').write_text('Scene help only', encoding='utf-8')
            (media / 'media_library.json').write_text(json.dumps({'items': [
                {'id': 'scene-one', 'title': 'Original Scene', 'kind': 'html',
                 'source': {'type': 'local_html', 'root': 'items/scene-one'}},
                {'id': 'scene-view', 'title': 'Original Scene-View 1', 'kind': 'html',
                 'crs_scene_bake': {'version': 1},
                 'source': {'type': 'local_html', 'root': 'items/scene-view'}},
                {'id': 'scene-help', 'title': 'Scene Help', 'kind': 'html',
                 'source': {'type': 'local_html', 'root': 'items/scene-help'}},
                {'id': 'photo', 'title': 'Photo', 'kind': 'image',
                 'source': {'type': 'local_file', 'path': 'items/photo/photo.png'}},
            ]}), encoding='utf-8')

            notices = module.content_notices(root)
            self.assertEqual(len(notices), 2)
            self.assertEqual([n.title for n in notices],
                             ['Card/Background: example', 'CRS HTML package: Original Scene'])
            self.assertEqual(module.notice_text(notices[0]),
                             'LiCeNsE.MD\n\nCard terms\n\n' + '-' * 40
                             + '\n\nnOtIcE.Md\n\nImage credit')
            self.assertEqual(notices[0].path, card / 'nOtIcE.Md')
            self.assertEqual(module.notice_text(notices[1]), 'notice.MD\n\nScene credit')
            self.assertEqual(notices[1].path, source / 'notice.MD')

    def test_symlinked_document_and_outside_media_root_are_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            card = root / 'component_packages' / 'installed' / 'cards' / 'example'
            card.mkdir(parents=True)
            outside = root / 'private.md'
            outside.write_text('private', encoding='utf-8')
            (card / 'LICENSE.md').symlink_to(outside)
            media = root / 'media'
            media.mkdir()
            (media / 'media_library.json').write_text(json.dumps({'items': [
                {'kind': 'html', 'source': {'type': 'local_html', 'root': '../private'}}
            ]}), encoding='utf-8')
            self.assertEqual(module.content_notices(root), [])

    def test_large_media_catalog_still_finds_package_documents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / 'media' / 'items' / 'scene'
            package.mkdir(parents=True)
            (package / 'LICENSE.md').write_text('Scene terms', encoding='utf-8')
            index = root / 'media' / 'media_library.json'
            index.write_text(json.dumps({'items': [
                {'kind': 'html', 'title': 'Scene',
                 'source': {'type': 'local_html', 'root': 'items/scene'},
                 'other_metadata': 'x' * (2 * 1024 * 1024)}
            ]}), encoding='utf-8')
            self.assertEqual(len(module.content_notices(root)), 1)


if __name__ == '__main__':
    unittest.main()
