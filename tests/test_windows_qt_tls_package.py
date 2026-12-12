"""Guard the reviewed local and hosted Windows TLS collection layouts."""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
from qt_tls_filter import MYSQL_HASHES, REVIEWED_SCHANNEL_SOURCE, _check_source, exclude_unused_qt_openssl
from windows_binary_provenance import MYSQL_DLLS, QT_OPENSSL_BACKEND, RETAINED_TLS


class FakePE:
    def __init__(self, path: str, *, fast_load: bool):
        assert fast_load
        self.path = Path(path)
        self.DIRECTORY_ENTRY_IMPORT = []
        self.DIRECTORY_ENTRY_DELAY_IMPORT = []

    def parse_data_directories(self, *, directories):
        assert directories == [1, 13]
        if self.path.name == "imports-backend.dll":
            self.DIRECTORY_ENTRY_IMPORT = [SimpleNamespace(dll=b"QOpenSSLBackend.dll")]
        if self.path.name == "delay-imports-pair.dll":
            self.DIRECTORY_ENTRY_DELAY_IMPORT = [SimpleNamespace(dll=b"libssl-3-x64.dll")]

    def close(self):
        pass


FAKE_PEFILE = SimpleNamespace(
    PE=FakePE,
    DIRECTORY_ENTRY={"IMAGE_DIRECTORY_ENTRY_IMPORT": 1,
                     "IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT": 13},
)


class QtTlsPackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / "source"
        obs = self.source / "chi_rho_studio" / "obs_control.py"
        obs.parent.mkdir(parents=True)
        obs.write_text('self._socket.open(QUrl(f"ws://{self.host}:{self.port}"))\n')
        self.package = self.root / "package"
        self.mysql = self.root / "mysql"
        self.python = self.root / "python"
        self.pyside = self.root / "site-packages/PySide6"
        self.toc = self.root / "Analysis-00.toc"
        self.rows = []
        self.hashes = {}
        for relative in (*RETAINED_TLS, QT_OPENSSL_BACKEND):
            if relative.startswith("_internal/PySide6/"):
                original = self.pyside / relative.removeprefix("_internal/PySide6/")
            else:
                original = self.python / "DLLs" / Path(relative).name
            self.add_binary(relative, original)

    def add_binary(self, relative, original):
        target = self.package / relative
        data = ("MZ test " + relative).encode()
        for path in (target, original):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.rows.append((relative.removeprefix("_internal/").replace("/", "\\"), str(original), "BINARY"))
        self.hashes[relative] = hashlib.sha256(data).hexdigest()

    def exclude(self):
        self.toc.write_text(repr(tuple(self.rows if i == 15 else [] for i in range(20))), encoding="utf-8")
        mysql_hashes = {Path(path).name: self.hashes[path] for path in MYSQL_DLLS if path in self.hashes}
        with (
            patch("qt_tls_filter.MYSQL_SOURCE", str(self.mysql).casefold()),
            patch.dict(MYSQL_HASHES, mysql_hashes),
            patch("qt_tls_filter._pyside_root", return_value=self.pyside),
            patch("qt_tls_filter.sys.base_prefix", str(self.python)),
            patch("qt_tls_filter.QT_OPENSSL_SHA256", self.hashes[QT_OPENSSL_BACKEND]),
        ):
            return exclude_unused_qt_openssl(self.package, self.source, self.toc,
                                             pefile_module=FAKE_PEFILE)

    def test_local_layout_removes_only_backend_and_reports_pair_never_collected(self):
        result = self.exclude()
        self.assertEqual(result["files"], [QT_OPENSSL_BACKEND])
        self.assertEqual(result["never_collected"], list(MYSQL_DLLS))
        self.assertEqual(result["omitted_mysql_dlls"], {})
        self.assertEqual(result["qt_openssl_backend"]["sha256"], self.hashes[QT_OPENSSL_BACKEND])
        self.assertFalse((self.package / QT_OPENSSL_BACKEND).exists())
        self.assertTrue(all((self.package / path).is_file() for path in RETAINED_TLS))

    def test_hosted_layout_keeps_its_separate_origin_and_hash_checks(self):
        for path in MYSQL_DLLS:
            self.add_binary(path, self.mysql / Path(path).name)
        result = self.exclude()
        self.assertEqual(result["files"], [QT_OPENSSL_BACKEND, *MYSQL_DLLS])
        self.assertEqual(result["never_collected"], [])
        self.assertEqual(set(result["omitted_mysql_dlls"]), {Path(path).name for path in MYSQL_DLLS})
        self.assertTrue(all(not (self.package / path).exists() for path in result["files"]))

    def test_hosted_layout_rejects_changed_mysql_inputs(self):
        for path in MYSQL_DLLS:
            self.add_binary(path, self.mysql / Path(path).name)
        destination, source, kind = self.rows[-1]
        alternative = self.root / Path(source).name
        alternative.write_bytes(Path(source).read_bytes())
        self.rows[-1] = (destination, str(alternative), kind)
        with self.assertRaisesRegex(RuntimeError, "reviewed MySQL runner path"):
            self.exclude()
        self.rows[-1] = (destination, source, kind)
        Path(source).write_bytes(b"changed")
        with self.assertRaisesRegex(RuntimeError, "TLS binary bytes changed"):
            self.exclude()
        self.assertTrue(all((self.package / path).is_file() for path in MYSQL_DLLS))

    def test_source_change_and_missing_retained_plugin_stop_before_removal(self):
        network = self.source / "chi_rho_studio" / "network.py"
        network.write_text("from PySide6.QtNetwork import QSslSocket\n")
        with self.assertRaisesRegex(RuntimeError, "references Qt TLS"):
            self.exclude()
        network.unlink()
        for relative in RETAINED_TLS:
            with self.subTest(relative=relative):
                path = self.package / relative
                data = path.read_bytes()
                path.unlink()
                with self.assertRaisesRegex(RuntimeError, "Unexpected TLS bundle inventory"):
                    self.exclude()
                path.write_bytes(data)
        self.assertTrue((self.package / QT_OPENSSL_BACKEND).is_file())

    def test_partial_duplicate_unexpected_and_toc_only_entries_are_rejected(self):
        path = MYSQL_DLLS[0]
        self.add_binary(path, self.mysql / Path(path).name)
        with self.assertRaisesRegex(RuntimeError, "Unexpected TLS bundle inventory"):
            self.exclude()
        (self.package / path).unlink()
        with self.assertRaisesRegex(RuntimeError, "Unexpected TLS binary TOC entry"):
            self.exclude()
        self.rows.pop()
        self.rows.append(self.rows[-1])
        with self.assertRaisesRegex(RuntimeError, "Unexpected TLS binary TOC entry"):
            self.exclude()
        self.rows.pop()
        for relative in ("_internal/duplicates/libssl-3.dll", "_internal/libcrypto-4.dll",
                         "_internal/PySide6/plugins/tls/unreviewed.dll"):
            with self.subTest(relative=relative):
                unexpected = self.package / relative
                unexpected.parent.mkdir(parents=True, exist_ok=True)
                unexpected.write_bytes(b"fixture")
                with self.assertRaisesRegex(RuntimeError, "Unexpected TLS bundle inventory"):
                    self.exclude()
                unexpected.unlink()
        self.assertTrue((self.package / QT_OPENSSL_BACKEND).is_file())

    def test_changed_backend_origin_or_pinned_bytes_stop_before_removal(self):
        destination, source, kind = self.rows[-1]
        original = Path(source)
        alternative = self.root / original.name
        alternative.write_bytes(original.read_bytes())
        self.rows[-1] = (destination, str(alternative), kind)
        with self.assertRaisesRegex(RuntimeError, "origin does not match the PySide6 wheel"):
            self.exclude()
        self.rows[-1] = (destination, source, kind)

        original.write_bytes(b"changed in both locations")
        target = self.package / QT_OPENSSL_BACKEND
        target.write_bytes(original.read_bytes())
        with self.assertRaisesRegex(RuntimeError, "TLS binary bytes changed"):
            self.exclude()
        self.assertTrue(target.is_file())

    def test_native_imports_delay_imports_and_name_references_block_local_removal(self):
        for name, data, message in (
            ("imports-backend.dll", b"MZ", "imports excluded"),
            ("delay-imports-pair.dll", b"MZ", "imports excluded"),
            ("dynamic-ansi.pyd", b"MZ LIBCRYPTO-3-X64.DLL", "references excluded"),
            ("dynamic-wide.exe", "qopensslbackend.dll".encode("utf-16-le"), "references excluded"),
        ):
            with self.subTest(name=name):
                path = self.package / name
                path.write_bytes(data)
                with self.assertRaisesRegex(RuntimeError, message):
                    self.exclude()
                path.unlink()
                self.assertTrue((self.package / QT_OPENSSL_BACKEND).is_file())

    def test_current_crs_sources_are_within_reviewed_qt_tls_scope(self):
        _check_source(Path(__file__).resolve().parents[1])

    def test_only_reviewed_transport_bytes_at_reviewed_path_are_allowed(self):
        data = b"from PySide6.QtNetwork import QSslSocket\n"
        digest = hashlib.sha256(data).hexdigest()
        transport = self.source / REVIEWED_SCHANNEL_SOURCE
        with patch("qt_tls_filter.REVIEWED_SCHANNEL_SHA256", digest):
            transport.write_bytes(data.replace(b"\n", b"\r\n"))
            result = self.exclude()
            self.assertEqual(result["files"], [QT_OPENSSL_BACKEND])
            self.assertFalse((self.package / QT_OPENSSL_BACKEND).exists())
            self.assertTrue(all((self.package / path).is_file() for path in RETAINED_TLS))

            transport.write_bytes(data + b"QSslSocket.setActiveBackend('openssl')\n")
            with self.assertRaisesRegex(RuntimeError, "Reviewed Schannel transport source changed"):
                _check_source(self.source)

            transport.write_bytes(data)
            other_dir = self.source / "chi_rho_studio" / "other"
            other_dir.mkdir()
            (other_dir / transport.name).write_bytes(data)
            with self.assertRaisesRegex(RuntimeError, "references Qt TLS"):
                _check_source(self.source)

    def test_reviewed_transport_does_not_exempt_secure_websockets(self):
        (self.source / "chi_rho_studio" / "other.py").write_text('URL = "wss://example.invalid"\n')
        with self.assertRaisesRegex(RuntimeError, "references Qt TLS or secure WebSockets"):
            _check_source(self.source)


if __name__ == "__main__":
    unittest.main()
