#!/usr/bin/env python3
"""Regression checks for effective language-manager keys and real locale gaps."""
import argparse
import ast
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
import sys

parser=argparse.ArgumentParser()
parser.add_argument('--root',type=Path,default=Path.cwd())
args,remaining=parser.parse_known_args()
PROJECT_ROOT=args.root.resolve()

def check_coverage(root):
    tree=ast.parse((root/'tests/smoke_test.py').read_text(encoding='utf-8'))
    function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='test_localization_schema_coverage')
    namespace={'Path':Path,'json':json}
    exec(compile(ast.Module(body=[function],type_ignores=[]),'<production smoke locale contract>','exec'),namespace)
    namespace[function.name](root)

def remove_key(payload,key):
    parts=key.split('.')
    for part in parts[:-1]: payload=payload[part]
    del payload[parts[-1]]

class LocaleCoverageTests(unittest.TestCase):
    def setUp(self):
        self.directory=TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root=Path(self.directory.name)
        (self.root/'chi_rho_studio').mkdir()
        for name in ('tests/smoke_test.py','locales/en-US.json','locales/ru-RU.json','locales/supplements/de-DE.json'):
            destination=self.root/name;destination.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(PROJECT_ROOT/name,destination)
    def source(self,name,code):
        (self.root/'chi_rho_studio'/name).write_text(code,encoding='utf-8')
    def delete(self,key):
        for code in ('en-US','ru-RU'):
            path=self.root/'locales'/f'{code}.json'
            payload=json.loads(path.read_text())
            remove_key(payload,key)
            path.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
    def test_current_workspace_schema_and_placeholders(self):
        check_coverage(PROJECT_ROOT)
    def test_wrapper_short_name_resolves_to_namespaced_key(self):
        self.source('language_manager.py',"self.tr('all', 'All')\nself.tr('count', '{shown} shown / {total} languages')\n")
        check_coverage(self.root)
    def test_missing_effective_key_still_fails(self):
        self.source('language_manager.py',"self.tr('all', 'All')\n")
        self.delete('settings.languages.manager.all')
        with self.assertRaisesRegex(AssertionError,'settings.languages.manager.all'):
            check_coverage(self.root)
    def test_regular_translation_missing_key_is_not_ignored(self):
        self.source('ordinary.py',"translator.tr('missing.actual_key', 'Fallback')\n")
        with self.assertRaisesRegex(AssertionError,'missing.actual_key'):
            check_coverage(self.root)
    def test_other_translator_in_manager_keeps_literal_namespace(self):
        self.source('language_manager.py',"owner.translator.tr('missing.actual_key', 'Fallback')\n")
        with self.assertRaisesRegex(AssertionError,'missing.actual_key'):
            check_coverage(self.root)
    def test_dynamic_header_key_is_checked(self):
        self.delete('settings.languages.manager.available_version')
        with self.assertRaisesRegex(AssertionError,'settings.languages.manager.available_version'):
            check_coverage(self.root)
    def test_optional_pack_version_does_not_change_translation_schema(self):
        path=self.root/'locales/ru-RU.json'
        payload=json.loads(path.read_text())
        payload['meta']['version']='2.3.4'
        path.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
        check_coverage(self.root)
    def test_native_review_metadata_is_optional_but_namespaced(self):
        path = self.root / "locales" / "ru-RU.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["meta"]["native_review"] = {
            "status": "reviewed",
            "translation_sha256": "0" * 64,
            "details": {"note": "Optional {review_note}"},
        }
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        check_coverage(self.root)
        payload["app"]["native_review"] = {"status": "not_reviewed"}
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(AssertionError):
            check_coverage(self.root)

    def test_missing_real_translation_still_fails_schema_parity(self):
        path=self.root/'locales/ru-RU.json'
        payload=json.loads(path.read_text())
        del payload['menu']['language']
        path.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
        with self.assertRaises(AssertionError): check_coverage(self.root)
    def test_russian_confirmation_placeholder_is_checked(self):
        path=self.root/'locales/ru-RU.json'
        payload=json.loads(path.read_text())
        payload['menu']['language_restart_confirmation']='Перезапустить сейчас?'
        path.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
        with self.assertRaises(AssertionError): check_coverage(self.root)

if __name__=='__main__': unittest.main(argv=[sys.argv[0],*remaining])
