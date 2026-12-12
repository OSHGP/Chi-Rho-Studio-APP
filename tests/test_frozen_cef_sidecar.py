"""Frozen CRS resolves its external CEF sidecar beside the EXE."""

import ast
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from chi_rho_studio.cef_runtime_paths import resolve_cef_helper


ROOT = Path(__file__).resolve().parents[1]


class FrozenCefSidecarTests(unittest.TestCase):
    def test_main_window_passes_workspace_application_root_to_cef(self):
        tree = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text(encoding='utf-8'))
        window = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                      and node.name == 'MainWindow')
        init = next(node for node in window.body if isinstance(node, ast.FunctionDef)
                    and node.name == '__init__')
        constructors = [node for node in ast.walk(init) if isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id == 'CefCustomHtmlManager']
        self.assertEqual(len(constructors), 1)
        root = next(keyword.value for keyword in constructors[0].keywords
                    if keyword.arg == 'application_root')
        self.assertEqual(ast.unparse(root), 'self.workspace.application_root')

    def test_frozen_layout_uses_exe_directory_without_override(self):
        with tempfile.TemporaryDirectory() as temporary:
            package = Path(temporary) / 'ChiRhoStudio'
            internal = package / '_internal'
            internal.mkdir(parents=True)
            helper = package / 'cef_custom_html_runtime/stage-windows/crs_cef_osr_helper.exe'
            helper.parent.mkdir(parents=True)
            helper.touch()
            helper.chmod(0o755)
            with patch('sys.platform', 'win32'), patch.dict(os.environ, {'CRS_CEF_HELPER': ''}):
                self.assertEqual(resolve_cef_helper(package), helper.resolve())
                self.assertNotEqual(resolve_cef_helper(internal), helper.resolve())


if __name__ == '__main__':
    unittest.main()
