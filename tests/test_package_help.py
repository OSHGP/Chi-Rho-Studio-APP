"""Native help windows and production integration, without starting CEF."""
from __future__ import annotations
import ast
import importlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import types
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtTest import QTest

ROOT = Path(__file__).resolve().parents[1]
pkg = types.ModuleType("_package_help_test_crs")
pkg.__path__ = [str(ROOT / "chi_rho_studio")]
sys.modules[pkg.__name__] = pkg
help_api = importlib.import_module(pkg.__name__ + ".package_help")
manifest = importlib.import_module(pkg.__name__ + ".html_scene_manifest")
text_safety = importlib.import_module(pkg.__name__ + ".text_safety")
duration = importlib.import_module(pkg.__name__ + ".scene_duration_editor")
template_manager = importlib.import_module(pkg.__name__ + ".template_manager")


def production(filename, name, methods=None, extra=None):
    tree = ast.parse((ROOT / "chi_rho_studio" / filename).read_text())
    node = next(n for n in tree.body if getattr(n, "name", None) == name)
    if methods is not None:
        node.body = [n for n in node.body if isinstance(n, ast.FunctionDef) and n.name in methods]
        node.bases = []
    ns = {n: getattr(QtWidgets, n) for n in dir(QtWidgets) if n.startswith("Q")}
    ns.update({"Qt": QtCore.Qt, "QEvent": QtCore.QEvent, "QPoint": QtCore.QPoint, "QSize": QtCore.QSize,
               "Path": Path, "json": json, "shutil": shutil, "tempfile": tempfile,
               "zipfile": zipfile, "stat": stat, "ID_RE": re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$"),
               "PACKAGE_TYPES": {"background", "card"}, "MediaLibraryError": ValueError,
               "plain_text_tooltip": text_safety.plain_text_tooltip,
               "SceneDurationEdit": duration.SceneDurationEdit,
               "_operator_icon": lambda _: QtGui.QIcon()})
    ns.update(extra or {})
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), node], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), filename, "exec"), ns)
    return ns[name]


class Translator:
    def tr(self, key, fallback):
        return fallback


class FileTests(unittest.TestCase):
    def test_root_only_case_insensitive_md_preferred_over_txt(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "assets").mkdir()
            (root / "assets/README.md").write_text("wrong nested help")
            self.assertIsNone(help_api.package_readme(root))
            (root / "ReadMe.txt").write_text("text")
            (root / "readme.MD").write_text("markdown")
            self.assertEqual(help_api.package_readme(root).name, "readme.MD")
            self.assertEqual(help_api.read_package_help(root, unavailable="missing", too_large="large"), "markdown")

    def test_symlinks_missing_and_nonfiles_are_not_read(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            package = root / "package"
            package.mkdir()
            (root / "outside.md").write_text("outside")
            try:
                (package / "README.md").symlink_to(root / "outside.md")
                (root / "linked-package").symlink_to(package, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("Symlinks unavailable")
            self.assertIsNone(help_api.package_readme(package))
            self.assertIsNone(help_api.package_readme(root / "linked-package"))
            self.assertIsNone(help_api.package_readme(root / "missing"))
            self.assertEqual(help_api.read_package_help(package, unavailable="missing", too_large="large"), "missing")

    def test_bounded_reads_bom_invalid_utf8_and_empty_file(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "README.md"
            path.write_bytes(b"\xef\xbb\xbf# Help\n\xff")
            self.assertEqual(help_api.read_package_help(root, unavailable="missing", too_large="large"), "# Help\n\ufffd")
            path.write_bytes(b"x" * (help_api.MAX_HELP_BYTES + 1))
            self.assertEqual(help_api.read_package_help(root, unavailable="missing", too_large="large"), "large")
            path.write_bytes(b"")
            self.assertEqual(help_api.read_package_help(root, unavailable="missing", too_large="large"), "")


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.owner = QtWidgets.QDialog()
        self.owner.setModal(True)
        self.entry = QtWidgets.QLineEdit(self.owner)
        self.controller = help_api.PackageHelpController(self.owner, Translator())
        self.owner.show()
        self.app.processEvents()

    def tearDown(self):
        self.owner.close()
        self.owner.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        self.app.processEvents()
        self.temp.cleanup()

    def make_help(self, text="# Instructions\n<script>alert(1)</script>\n![x](file:///secret)"):
        (self.root / "README.md").write_text(text)
        self.controller.set_package(self.root, "Package A")
        self.controller.button.click()
        self.app.processEvents()
        return self.controller.window

    def test_modeless_safe_readonly_and_owner_remains_editable(self):
        window = self.make_help()
        self.assertFalse(window.isModal())
        self.assertEqual(window.windowModality(), QtCore.Qt.WindowModality.NonModal)
        self.assertTrue(self.controller.text.isReadOnly())
        displayed = self.controller.text.toPlainText()
        self.assertIn("Instructions", displayed)
        self.assertIn("<script>alert(1)</script>", displayed)
        self.assertIn("file:///secret", displayed)
        self.assertNotIn("\ufffc", displayed)
        self.assertTrue(self.owner.isEnabled())
        self.entry.setFocus()
        QTest.keyClicks(self.entry, "Changed while help open")
        self.assertEqual(self.entry.text(), "Changed while help open")
        self.assertTrue(window.isVisible())

    def test_repeated_open_reuses_window_and_preserves_position(self):
        window = self.make_help("\n\n".join(str(n) for n in range(100)))
        self.controller.text.verticalScrollBar().setValue(20)
        position = self.controller.text.verticalScrollBar().value()
        self.controller.show_help()
        self.assertIs(window, self.controller.window)
        self.assertEqual(self.controller.text.verticalScrollBar().value(), position)
        window.close()
        self.controller.show_help()
        self.assertIs(window, self.controller.window)
        self.assertTrue(window.isVisible())

    def test_navigation_updates_open_help_and_missing_package_closes_it(self):
        window = self.make_help()
        next_root = self.root / "next"
        next_root.mkdir()
        (next_root / "README.txt").write_text("Package B instructions")
        self.controller.set_package(next_root, "Package B")
        self.assertIs(window, self.controller.window)
        self.assertEqual(self.controller.text.toPlainText(), "Package B instructions")
        self.assertIn("Package B", window.windowTitle())
        self.controller.set_package(None, "Image")
        self.assertTrue(self.controller.button.isHidden())
        self.assertFalse(window.isVisible())

    def test_owner_finished_closes_help_and_removed_readme_hides_button(self):
        window = self.make_help()
        self.owner.reject()
        self.assertFalse(window.isVisible())
        (self.root / "README.md").unlink()
        self.controller.show_help()
        self.assertTrue(self.controller.button.isHidden())
        self.assertFalse(window.isVisible())

    def test_control_info_uses_literal_tooltip_and_existing_info_button(self):
        Info = production("main_window.py", "_InfoToolButton")
        label = production("main_window.py", "_scene_control_help_label", extra={"_InfoToolButton": Info})
        note = '<img src="file:///secret">\n00:00 = end'
        widget = label("Play Length", note, Translator())
        info = widget.findChild(Info)
        self.assertIn("&lt;img", info.toolTip())
        self.assertNotIn('<img src=', info.toolTip())
        self.assertEqual(info.accessibleDescription(), note)
        # The production repeatable text editor also uses the help-label helper.
        Repeatable = production("main_window.py", "_HtmlSceneRepeatableEditor", {"_create_child_editor"}, {"_scene_control_help_label": label})
        host = Repeatable()
        host.translator = Translator()
        host._emit_changed = lambda *_: None
        editor, wrapped = host._create_child_editor({"id": "delay", "type": "text", "label": "Delay", "format": "duration", "help": note}, "15")
        self.assertEqual(editor.text(), "00:15")
        self.assertIsNotNone(wrapped.findChild(Info))


class ContractTests(unittest.TestCase):
    def test_help_schema_rejects_nontext_or_unbounded_notes(self):
        base = {"id": "timing", "type": "text", "label": "Time", "help": "  Whole seconds or mm:ss  "}
        self.assertEqual(manifest._normalize_controls([base])[0]["help"], "Whole seconds or mm:ss")
        for invalid in [False, {}, "x" * 4001]:
            with self.assertRaises(manifest.HtmlSceneManifestError):
                manifest._normalize_controls([{**base, "help": invalid}])

    def test_media_root_handles_nested_entry_and_rejects_workspace_escape(self):
        Library = production("media_library.py", "MediaLibrary", {"html_package_root", "_absolute_relative"})
        lib = Library()
        with tempfile.TemporaryDirectory() as folder:
            lib.root = Path(folder)
            item = {"kind": "html", "source": {"type": "local_html", "root": "media/one", "entry_point": "pages/index.html"}}
            self.assertEqual(lib.html_package_root(item), lib.root / "media/one")
            self.assertIsNone(lib.html_package_root({"kind": "video"}))
            item["source"]["root"] = "../outside"
            self.assertIsNone(lib.html_package_root(item))

    def test_component_roots_keep_guest_bundled_and_host_separate(self):
        Manager = production("template_manager.py", "TemplateManager", {"component_package_root", "_type_root", "_bundled_type_root", "_guest_type_root"})
        manager = Manager()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            manager.backgrounds_root = root / "installed/backgrounds"
            manager.cards_root = root / "installed/cards"
            manager.bundled_backgrounds_root = root / "bundled/backgrounds"
            manager.bundled_cards_root = root / "bundled/cards"
            manager.guest_root = root / "guest"
            for source, expected in [("installed", manager.backgrounds_root), ("bundled", manager.bundled_backgrounds_root), ("guest", manager.guest_root / "backgrounds")]:
                self.assertEqual(manager.component_package_root({"package_type": "background", "id": "shared.id", "source": source}), expected / "shared.id")
            self.assertIsNone(manager.component_package_root({"package_type": "background_image", "id": "shared.id", "source": "installed"}))
            self.assertIsNone(manager.component_package_root({"package_type": "background", "id": "../other", "source": "installed"}))

    def test_installer_retains_readme_but_still_rejects_other_documents_and_symlinks(self):
        def write_package(archive, package_id, entry, contents):
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("manifest.json", json.dumps({
                    "package_type": "background", "id": package_id, "name": "Test Background",
                    "version": "1.0", "render_mode": "html_css",
                }))
                z.writestr("style.css", ".background {color: red}")
                z.writestr(entry, contents)

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bundled = root / "bundled"
            bundled.mkdir()
            manager = template_manager.TemplateManager(root / "installed", bundled)
            cases = [
                ("README.md", None),
                ("Readme.TXT", None),
                ("notes.md", "Unsupported package asset type"),
                ("bad.exe", "Executable or native-code files are not allowed"),
            ]
            for index, (filename, rejection) in enumerate(cases):
                archive = root / f"package{index}.zip"
                package_id = f"test{index}"
                contents = "# Instructions <script>literal</script>"
                write_package(archive, package_id, filename, contents)
                with self.subTest(filename=filename):
                    if rejection is None:
                        manager.install(archive)
                        readme = manager.backgrounds_root / package_id / filename
                        self.assertEqual(readme.read_text(encoding="utf-8"), contents)
                    else:
                        with self.assertRaisesRegex(ValueError, rejection):
                            manager.install(archive)

            entry = zipfile.ZipInfo("README.md")
            entry.create_system = 3
            entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            symlink_archive = root / "symlink.zip"
            write_package(symlink_archive, "symlink-test", entry, "../outside")
            with self.assertRaisesRegex(ValueError, "The package contains an unsafe path"):
                manager.install(symlink_archive)


if __name__ == "__main__":
    unittest.main()
