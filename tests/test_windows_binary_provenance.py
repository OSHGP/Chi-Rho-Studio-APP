import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
from windows_binary_provenance import (
    MYSQL_DLLS, OPENSSL_DLLS, QT_OPENSSL_BACKEND, QT_TLS_PLUGINS, RETAINED_TLS,
    record, verify_public_metadata,
)
from windows_ucrt_filter import UCRT_DLLS

OMITTED = {"files": [QT_OPENSSL_BACKEND], "never_collected": list(MYSQL_DLLS),
           "retained": list(RETAINED_TLS), "omitted_mysql_dlls": {}}


def add_qt_tls(package, source_dir, entries):
    for relative in (*QT_TLS_PLUGINS, QT_OPENSSL_BACKEND):
        destination = relative.removeprefix("_internal/")
        original = source_dir / destination
        original.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(destination.encode())
        entries.append((destination, str(original), "BINARY"))
        if relative in QT_TLS_PLUGINS:
            bundled = package / relative
            bundled.parent.mkdir(parents=True, exist_ok=True)
            bundled.write_bytes(original.read_bytes())


class BinaryProvenanceTests(unittest.TestCase):
    def test_captures_collection_origins_and_rejects_changed_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            python_base = patch("windows_binary_provenance.sys.base_prefix", str(root))
            python_base.start()
            self.addCleanup(python_base.stop)
            package = root / "candidate"
            originals = root / "build_inputs"
            (package / "_internal").mkdir(parents=True)
            originals.mkdir()
            entries = []
            for name in OPENSSL_DLLS:
                data = ("actual contents of " + name).encode()
                source = originals / name
                source.write_bytes(data)
                (package / "_internal" / name).write_bytes(data)
                entries.append((name, str(source), "BINARY"))
            runtime_hashes = {}
            for name in ("PySide6/opengl32sw.dll", "pyexpat.pyd"):
                data = ("actual contents of " + name).encode()
                source = originals / name
                source.parent.mkdir(exist_ok=True)
                source.write_bytes(data)
                target = package / "_internal" / name
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(data)
                runtime_hashes[name] = hashlib.sha256(data).hexdigest()
                entries.append((name, str(source), "EXTENSION" if name.endswith(".pyd") else "BINARY"))
            runtime_attributions = {
                "mesa_llvm": {"binary": "_internal/PySide6/opengl32sw.dll",
                             "sha256": runtime_hashes["PySide6/opengl32sw.dll"]},
                "cpython": {"binaries": {"pyexpat.pyd": runtime_hashes["pyexpat.pyd"]}},
            }
            add_qt_tls(package, originals, entries)
            # PyInstaller 6.22.3 Analysis._GUTS has 20 fields.
            guts = tuple(entries if i == 15 else [] for i in range(20))
            toc = root / "Analysis-00.toc"
            toc.write_text(repr(guts))
            cef_directx = {"retained_dawn_dxc": {"file": "dxcompiler.dll"},
                          "omitted_microsoft_sdk_dlls": {"dxil.dll": "example hash"}}
            ucrt = {"removed": [], "never_collected": list(UCRT_DLLS)}
            report = record(toc, package, omitted_qt_openssl=OMITTED, ucrt_inventory=ucrt,
                            cef_directx=cef_directx,
                            runtime_attributions=runtime_attributions)
            self.assertEqual(set(report["dlls"]), set(OPENSSL_DLLS))
            self.assertEqual(report["dlls"]["libssl-3.dll"]["source_kind"], "Python base installation")
            self.assertNotIn(str(root), json.dumps(report))
            self.assertNotIn("build_source_path", json.dumps(report))
            self.assertEqual(report["cef_directx_payload"], cef_directx)
            self.assertEqual(report["ucrt_inventory"], ucrt)
            self.assertEqual(json.loads((package / "third_party_licenses" /
                                         "binary-provenance.json").read_text()), report)
            (originals / "pyexpat.pyd").write_bytes(b"wrong collected source")
            with self.assertRaisesRegex(ValueError, "binary collection origin: pyexpat.pyd"):
                record(toc, package, omitted_qt_openssl=OMITTED, runtime_attributions=runtime_attributions)
            (package / "_internal" / "libssl-3.dll").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed after collection"):
                record(toc, package, omitted_qt_openssl=OMITTED)

    def test_ucrt_provenance_requires_exact_toc_and_final_package(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            python_base = patch("windows_binary_provenance.sys.base_prefix", str(root))
            python_base.start()
            self.addCleanup(python_base.stop)
            package = root / "candidate"
            (package / "_internal").mkdir(parents=True)
            entries = []
            for name in OPENSSL_DLLS:
                source = root / name
                source.write_bytes(name.encode())
                (package / "_internal" / name).write_bytes(name.encode())
                entries.append((name, str(source), "BINARY"))
            add_qt_tls(package, root / "wheel", entries)
            toc = root / "Analysis-00.toc"

            def check(rows, claim):
                toc.write_text(repr(tuple(rows if i == 15 else [] for i in range(20))))
                return record(toc, package, omitted_qt_openssl=OMITTED, ucrt_inventory=claim)

            absent = {"removed": [], "never_collected": list(UCRT_DLLS)}
            historical = {"removed": list(UCRT_DLLS), "never_collected": []}
            self.assertEqual(check(entries, absent)["ucrt_inventory"], absent)
            historical_entries = [(name, str(root / "inputs" / name), "BINARY")
                                  for name in UCRT_DLLS]
            self.assertEqual(check(entries + historical_entries, historical)["ucrt_inventory"],
                             historical)
            for rows, claim in (
                (entries, historical),
                (entries + historical_entries, absent),
                (entries + historical_entries[:-1], historical),
                (entries + historical_entries + historical_entries[:1], historical),
                (entries + historical_entries + [("ucrtbased.dll", str(root), "BINARY")], historical),
                (entries + historical_entries + [("nested/ucrtbase.dll", str(root), "BINARY")], historical),
                (entries + historical_entries[:-1] + [
                    (UCRT_DLLS[-1], str(root), "DATA")], historical),
            ):
                with self.subTest(rows=len(rows), claim=claim, tail=rows[-1]):
                    with self.assertRaisesRegex(ValueError, "UCRT provenance"):
                        check(rows, claim)
            (package / "_internal" / "ucrtbase.dll").write_bytes(b"unexpected")
            with self.assertRaisesRegex(ValueError, "UCRT provenance"):
                check(entries, absent)

    def test_excluded_qt_openssl_must_not_remain(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            python_base = patch("windows_binary_provenance.sys.base_prefix", str(root))
            python_base.start()
            self.addCleanup(python_base.stop)
            package = root / "candidate"
            (package / "_internal").mkdir(parents=True)
            entries = []
            for name in OPENSSL_DLLS:
                path = root / name
                path.write_bytes(name.encode())
                (package / "_internal" / name).write_bytes(name.encode())
                entries.append((name, str(path), "BINARY"))
            add_qt_tls(package, root / "wheel", entries)
            toc = root / "Analysis-00.toc"
            toc.write_text(repr(tuple(entries if i == 15 else [] for i in range(20))))
            self.assertEqual(record(toc, package, omitted_qt_openssl=OMITTED)["omitted_qt_openssl"], OMITTED)
            (package / "_internal" / "libssl-3-x64.dll").write_bytes(b"unexpected")
            with self.assertRaisesRegex(ValueError, "Unexpected or missing TLS binary"):
                record(toc, package, omitted_qt_openssl=OMITTED)


    def test_rejects_local_paths_in_metadata_keys_values_and_nested_records(self):
        for local_path in (
            r"C:\private\build", "D:/private/build", r"\\server\private",
            "/home/private/build", "pkg @ file:///C:/private/build",
            r"build:C:\Users\private\build", "origin:/home/private/build",
            "origin://server/private", r"origin:\\server\private",
            "origin:file:///home/private/build", "origin:https:/home/private/build",
            r"upstream:https://example.org/source build:C:\Users\private\build",
        ):
            with self.subTest(local_path=local_path):
                with self.assertRaisesRegex(ValueError, "Absolute build path"):
                    verify_public_metadata({"origins": [{"source": local_path}]})
                with self.assertRaisesRegex(ValueError, "Absolute build path"):
                    verify_public_metadata({local_path: "hash"})

    def test_accepts_https_urls_and_package_relative_paths(self):
        verify_public_metadata({
            "PySide6/plugins/tls/plugin.dll": "hash",
            r"PySide6\plugins\tls\plugin.dll": "hash",
            "upstream": "https://example.org/source",
            "description": [
                "upstream:HTTPS://example.org:443/source",
                "member:PySide6/plugins/tls/plugin.dll",
            ],
        })


if __name__ == "__main__":
    unittest.main()
