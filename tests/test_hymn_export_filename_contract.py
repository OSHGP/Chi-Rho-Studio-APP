"""Check filename generation through the same instance call used by export."""
import ast
from pathlib import Path
import re
import unittest

class HymnExportFilenameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'
        tree = ast.parse(source.read_text(encoding='utf-8'))
        dialog = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'SettingsDialog')
        method = next(n for n in dialog.body if isinstance(n, ast.FunctionDef) and n.name == '_safe_hymn_export_name')
        module = ast.Module(body=[ast.ClassDef(name='ExportNames', bases=[], keywords=[], body=[method], decorator_list=[])], type_ignores=[])
        ns = {'re': re}
        exec(compile(ast.fix_missing_locations(module), str(source), 'exec'), ns)
        cls.dialog = ns['ExportNames']()

    def test_single_hymn_instance_call(self):
        self.assertEqual(self.dialog._safe_hymn_export_name({'title': 'Amazing Grace'}), 'Amazing Grace')

    def test_multiple_hymns_instance_calls(self):
        names = [self.dialog._safe_hymn_export_name(hymn) for hymn in [
            {'title': 'Куплет / Припев'}, {'title': 'CON'}, {'title': ''}]]
        self.assertEqual(names, ['Куплет _ Припев', 'CON_', 'hymn'])

if __name__ == '__main__': unittest.main()
