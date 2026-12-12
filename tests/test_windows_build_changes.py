"""Prevent missed Windows builds and repeated builds for release documents."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("windows_build_changes", ROOT / "packaging/windows_build_changes.py")
changes = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(changes)


class WindowsBuildChangesTests(unittest.TestCase):
    def test_application_and_all_packaging_filters_request_builds(self):
        for path in ("app.py", "requirements.txt", "version.json", "chi_rho_studio/main_window.py",
                     "packaging/qt_tls_filter.py", "templates/standard_renderer/index.html",
                     "assets/icon.png", "locales/en.json", "examples/controller-test/controller.js",
                     "cef_custom_html_runtime/src/shared_framebuffer.h",
                     "tests/test_cef_shared_framebuffer.cpp"):
            with self.subTest(path=path):
                self.assertTrue(changes.build_input(path))

    def test_release_materials_and_workflow_only_changes_use_linux(self):
        for path in ("docs/guide.md", "README.md", "LICENSE", "LICENSE-SCOPE.md",
                     "cef_custom_html_runtime/LICENSE-CEF.txt", "examples/controller-test/LICENSE.md",
                     "packaging/release_licenses/Qt/attribution-metadata-raw.json",
                     ".github/workflows/windows-portable-exe.yml", ".gitignore",
                     "packaging/windows_build_changes.py", "tests/test_windows_notice_collection.py"):
            with self.subTest(path=path):
                self.assertFalse(changes.build_input(path))

    def test_leading_license_comments_do_not_request_compilation(self):
        for path, old, new in (
            ("cef_custom_html_runtime/src/helper.cpp", b"// old notice\nint main() {}\n",
             b"// new notice\n/* license */\nint main() {}\n"),
            ("cef_custom_html_runtime/CMakeLists.txt", b"# old notice\nproject(CRS)\n",
             b"# new notice\nproject(CRS)\n"),
            ("chi_rho_studio/a.py", b"# old notice\nx = 1\n", b"# new notice\nx = 1\n"),
        ):
            with self.subTest(path=path):
                self.assertEqual(changes.without_header(path, old), changes.without_header(path, new))

    def test_executable_strings_and_embedded_comments_are_preserved(self):
        for path, old, new in (
            ("x.cpp", b'const char* x = "// old";', b'const char* x = "// new";'),
            ("x.cpp", b"int x = 1; // old\n", b"int x = 1; // new\n"),
            ("x.cpp", b"// notice\n#define X 1\n", b"// notice\n#define X 2\n"),
            ("x.py", b"# coding: utf-8\nx = 1\n", b"# coding: latin-1\nx = 1\n"),
            ("x.py", b'"old module docstring"\n', b'"new module docstring"\n'),
            ("a.html", b"<!-- old -->\n<div/>", b"<!-- new -->\n<div/>"),
            ("x.cpp", b"// comment\nint x = 1;\n", b"// comment\\\nint x = 1;\n"),
            ("x.cpp", b"// notice\nint x = __LINE__;\n", b"// notice\n// second line\nint x = __LINE__;\n"),
            ("CMakeLists.txt", b"#[[\nproject(CRS)\n#]]\n", b"# note\nproject(CRS)\n#]]\n"),
        ):
            with self.subTest(path=path):
                self.assertNotEqual(changes.without_header(path, old), changes.without_header(path, new))

    def test_commit_range_includes_additions_deletions_and_renames(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

            def write(path, text):
                file = root / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(text)

            git("init", "-q")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.invalid")
            write("cef_custom_html_runtime/src/helper.cpp", "// old notice\nint x = 1;\n")
            write("chi_rho_studio/old.py", "x = 1\n")
            git("add", ".")
            git("commit", "-qm", "base")
            base = git("rev-parse", "HEAD")
            write("cef_custom_html_runtime/src/helper.cpp", "// new license\nint x = 1;\n")
            write("LICENSE", "updated release terms\n")
            git("add", ".")
            git("commit", "-qm", "notices")
            notices = git("rev-parse", "HEAD")
            self.assertEqual(changes.changed_build_inputs(root, base, notices), [])
            git("mv", "chi_rho_studio/old.py", "chi_rho_studio/new.py")
            write("templates/renderer.html", "<div>new renderer</div>\n")
            git("add", ".")
            git("commit", "-qm", "application")
            head = git("rev-parse", "HEAD")
            self.assertEqual(changes.changed_build_inputs(root, base, head),
                             ["chi_rho_studio/new.py", "chi_rho_studio/old.py", "templates/renderer.html"])
            # A force push can point to a non-descendant; compare both trees.
            self.assertEqual(changes.changed_build_inputs(root, head, base),
                             ["chi_rho_studio/new.py", "chi_rho_studio/old.py", "templates/renderer.html"])

    def test_manual_and_unavailable_history_request_builds(self):
        for event, before in (("workflow_dispatch", ""), ("push", "0" * 40), ("push", "f" * 40)):
            with self.subTest(event=event, before=before), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "output"
                result = subprocess.run(
                    [sys.executable, str(ROOT / "packaging/windows_build_changes.py"),
                     "--event", event, "--before", before],
                    env={**os.environ, "GITHUB_OUTPUT": str(output)}, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(output.read_text(), "build=true\n")


if __name__ == "__main__":
    unittest.main()
