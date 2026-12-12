"""Check that license collection copies exact bytes and records gaps."""
from __future__ import annotations

import json
import hashlib
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
from build_windows_source_bundle import FFMPEG_CONFIGURATION, FFMPEG_DLLS
from collect_windows_notices import collect, CURATED
from windows_cef_payload import DAWN_DXC, OMITTED_SDK_DLLS, SIDECAR
from qt_third_party import REQUIRED_DLLS
from windows_runtime_notices import MESA_BINARY, PYTHON_VERSION, RUNTIME_BINARIES
from windows_ucrt_filter import UCRT_DLLS, exclude_unused_ucrt


class FakeDistribution:
    version = "1.2.3"

    def __init__(self, root: Path):
        self.root = root
        self.files = ["thing-1.2.3.dist-info/licenses/LICENSE.txt",
                      "thing-1.2.3.dist-info/METADATA",
                      "thing-1.2.3.dist-info/licenses/NOTICE.md",
                      "thing-1.2.3.dist-info/licenses/LGPL-3.0-only.txt"]

    def locate_file(self, member: object) -> Path:
        return self.root / str(member)


class NoticeCollectionTests(unittest.TestCase):
    def test_exact_bytes_and_missing_distributions_recorded(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            package = root / "candidate"
            (package / "_internal").mkdir(parents=True)
            site = root / "site"
            source = site / "thing-1.2.3.dist-info" / "licenses"
            source.mkdir(parents=True)
            (source / "LICENSE.txt").write_bytes(b"exact license\r\n")
            (source / "NOTICE.md").write_bytes(b"exact notice\n")
            (source / "LGPL-3.0-only.txt").write_bytes(b"full license\n")
            (site / "thing-1.2.3.dist-info" / "METADATA").write_text("not a license")
            prefix = root / "python"
            prefix.mkdir()
            (prefix / "LICENSE.txt").write_bytes(b"python license\r\n")

            def distribution(name):
                if name == "qrcode":
                    return FakeDistribution(site)
                from importlib.metadata import PackageNotFoundError
                raise PackageNotFoundError(name)

            with patch("collect_windows_notices.metadata.distribution", distribution):
                index = collect(package, python_prefix=prefix)
            files = index["distributions"]["qrcode"]["files"]
            self.assertEqual(len(files), 3)
            self.assertEqual((package / files[0]).read_bytes(), b"full license\n")
            self.assertEqual((package / files[1]).read_bytes(), b"exact license\r\n")
            self.assertEqual(index["distributions"]["PySide6"]["status"],
                             "distribution not installed")
            self.assertNotIn("PySide6-Pdf", index["distributions"])
            self.assertEqual((package / index["python"]["file"]).read_bytes(),
                             b"python license\r\n")
            self.assertEqual(json.loads((package / "third_party_licenses" /
                                         "collection-index.json").read_text()), index)
            with self.assertRaises(FileExistsError):
                collect(package, python_prefix=prefix)

    def test_versioned_terms_and_commercial_only_warning(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            package = root / "candidate"
            internal = package / "_internal"
            (internal / "PySide6").mkdir(parents=True)
            for name in REQUIRED_DLLS:
                (internal / "PySide6" / name).write_bytes(b"Qt")
            (internal / "PySide6" / "Qt6Pdf.dll").write_bytes(b"Qt PDF")
            pdf_plugin = internal / "PySide6" / "plugins" / "imageformats" / "qpdf.dll"
            pdf_plugin.parent.mkdir(parents=True)
            pdf_plugin.write_bytes(b"Qt PDF plugin")
            for name in FFMPEG_DLLS:
                (internal / "PySide6" / name).write_bytes(b"FFmpeg" + FFMPEG_CONFIGURATION.encode("ascii") + b"\0")
            (internal / "libcrypto-3.dll").write_bytes(b"OpenSSL 3.0.16")
            (internal / "libssl-3.dll").write_bytes(b"Python OpenSSL")
            schannel = internal / "PySide6" / "plugins" / "tls" / "qschannelbackend.dll"
            schannel.parent.mkdir(parents=True)
            schannel.write_bytes(b"Qt Schannel")
            prefix = root / "python"
            prefix.mkdir()

            class QtDistribution:
                files = ["pyside6.dist-info/licenses/LicenseRef-Qt-Commercial.txt"]

                def __init__(self, version):
                    self.version = version

                def locate_file(self, member):
                    return root / str(member)

            license = root / "pyside6.dist-info" / "licenses"
            license.mkdir(parents=True)
            (license / "LicenseRef-Qt-Commercial.txt").write_text("commercial reference")

            def distribution(name):
                return QtDistribution("6.12.0.140" if name == "PySide6-Pdf" else "6.12.0")

            (prefix / "LICENSE.txt").write_bytes(b"original Python license")
            hashes = {}
            for name in RUNTIME_BINARIES:
                data = name.encode("ascii")
                (internal / name).write_bytes(data)
                hashes[name] = hashlib.sha256(data).hexdigest()
            historical = root / "historical"
            shutil.copytree(package, historical)
            for name in UCRT_DLLS:
                (historical / "_internal" / name).write_bytes(b"app-local copy")
            license_root = root / "verified/packaging/release_licenses"
            shutil.copytree(Path(__file__).resolve().parents[1] / "packaging/release_licenses",
                            license_root)
            with patch("collect_windows_notices.metadata.distribution", distribution), \
                 patch("collect_windows_notices.sys.version", PYTHON_VERSION), \
                 patch("windows_runtime_notices.RUNTIME_BINARIES", hashes):
                with patch("qt_third_party.__file__", str(root / "launcher/qt_third_party.py")):
                    index = collect(package, python_prefix=prefix, license_root=license_root,
                                    ucrt_inventory=exclude_unused_ucrt(package))
                collect(historical, python_prefix=prefix,
                        ucrt_inventory=exclude_unused_ucrt(historical))
            self.assertIn("commercial reference only", index["distributions"]["PySide6"]["status"])
            self.assertEqual(index["distributions"]["PySide6-Pdf"]["version"], "6.12.0.140")
            self.assertEqual(set(index["curated_terms"]), set(CURATED))
            for entry in index["curated_terms"].values():
                self.assertEqual((package / entry["file"]).read_bytes(),
                                 (Path(__file__).resolve().parents[1] / "packaging" /
                                  "release_licenses" / next(name for name, data in CURATED.items()
                                                            if data[0] == entry["sha256"])).read_bytes())
            self.assertTrue(index["release_gate"].startswith("OPEN"))
            self.assertEqual(index["qt_third_party"]["attribution_count"], 53)
            self.assertEqual(set(index["ffmpeg"]["dlls"]), set(FFMPEG_DLLS))
            self.assertEqual(index["ffmpeg"]["configuration"], FFMPEG_CONFIGURATION)
            notice = (package / "THIRD_PARTY_NOTICES.md").read_text()
            self.assertIn("Qt for Python", notice)
            self.assertIn("third_party_licenses/Qt/THIRD_PARTY.md", notice)
            self.assertIn("SOURCE_AND_REPLACEMENT.md", notice)
            self.assertIn("Windows Schannel TLS plugin", notice)
            self.assertIn("No app-local UCRT/API-set copies were collected", notice)
            self.assertNotIn("43 historical app-local UCRT/API-set copies were removed", notice)
            historical_notice = (historical / "THIRD_PARTY_NOTICES.md").read_text()
            self.assertIn("43 historical app-local UCRT/API-set copies were removed", historical_notice)
            self.assertNotIn("No app-local UCRT/API-set copies were collected", historical_notice)
            self.assertNotIn("two OpenSSL DLL pairs", notice)
            self.assertIn("Mesa llvmpipe 11.2.2 with LLVM 3.6.2", notice)
            self.assertIn("third_party_licenses/upstream/CPython/", notice)
            sections = index["runtime_attributions"]
            mesa = sections["mesa_llvm"]
            self.assertEqual(mesa["sha256"], hashes[MESA_BINARY])
            self.assertEqual(mesa["binary"], "_internal/" + MESA_BINARY)
            python = sections["cpython"]
            self.assertEqual(python["version"], PYTHON_VERSION)
            self.assertEqual((package / index["python"]["file"]).read_bytes(),
                             b"original Python license")
            self.assertEqual(python["binaries"], {k: v for k, v in hashes.items() if k != MESA_BINARY})
            for section in sections.values():
                for notice in section["notices"].values():
                    self.assertEqual(hashlib.sha256((package / notice["file"]).read_bytes()).hexdigest(),
                                     notice["sha256"])
                    self.assertTrue(notice["upstream"].startswith("https://"))

    def test_runtime_attribution_rejects_changed_runtime_or_notice(self):
        from windows_runtime_notices import collect as collect_runtime

        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp) / "candidate"
            internal = package / "_internal"
            (internal / "PySide6").mkdir(parents=True)
            python_license = package / "original-license.txt"
            python_license.write_bytes(b"Python license")
            python_entry = {"version": PYTHON_VERSION, "file": python_license.name}
            hashes = {}
            for name in RUNTIME_BINARIES:
                data = name.encode("ascii")
                (internal / name).write_bytes(data)
                hashes[name] = hashlib.sha256(data).hexdigest()
            root = Path(temp) / "licenses"
            with patch("windows_runtime_notices.RUNTIME_BINARIES", hashes):
                for name in (MESA_BINARY, "python312.dll", "pyexpat.pyd", "_decimal.pyd", "_lzma.pyd"):
                    with self.subTest(binary=name):
                        binary = internal / name
                        binary.write_bytes(b"changed")
                        with self.assertRaisesRegex(ValueError, "runtime binary missing or changed"):
                            collect_runtime(package, root, python_entry)
                        binary.write_bytes(name.encode("ascii"))
                with self.assertRaisesRegex(ValueError, "CPython version changed"):
                    collect_runtime(package, root, {**python_entry, "version": "3.12.11"})
                with self.assertRaisesRegex(ValueError, "CPython license missing"):
                    collect_runtime(package, root, {"version": PYTHON_VERSION})
                with self.assertRaisesRegex(ValueError, "Runtime notice missing or changed"):
                    collect_runtime(package, root, python_entry)
                source = Path(__file__).resolve().parents[1] / "packaging/release_licenses"
                from shutil import copytree
                copytree(source / "MesaLLVM", root / "MesaLLVM")
                copytree(source / "CPython", root / "CPython")
                (root / "CPython/EXPAT-COPYING.txt").write_text("changed license", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "CPython/EXPAT-COPYING"):
                    collect_runtime(package, root, python_entry)

    def test_only_dawn_is_credited_as_distributed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            package = root / "candidate"
            stage = package / SIDECAR
            stage.mkdir(parents=True)
            resources = b"fixture resource pack"
            (stage / "resources.pak").write_bytes(resources)
            dawn = b"fixture Dawn binary"
            (stage / "dxcompiler.dll").write_bytes(dawn)
            dawn_metadata = {**DAWN_DXC, "sha256": hashlib.sha256(dawn).hexdigest()}
            provenance = {"retained_dawn_dxc": {"file": "dxcompiler.dll", **dawn_metadata},
                          "omitted_microsoft_sdk_dlls": OMITTED_SDK_DLLS}
            license_root = root / "verified/packaging/release_licenses"
            shutil.copytree(Path(__file__).resolve().parents[1] / "packaging/release_licenses",
                            license_root)
            with patch("chromium_credits.__file__", str(root / "launcher/chromium_credits.py")), \
                 patch("chromium_credits.CEF_RESOURCES_SHA256", hashlib.sha256(resources).hexdigest()), \
                 patch("collect_windows_notices.DAWN_DXC", dawn_metadata):
                index = collect(package, python_prefix=root, license_root=license_root,
                                cef_directx=provenance)
            self.assertEqual(index["chromium"]["entries"], 764)
            self.assertEqual((package / "third_party_licenses/Chromium/LICENSE").read_bytes(),
                             (license_root / "Chromium/LICENSE").read_bytes())
            directx = index["directx_shader_compiler"]
            self.assertEqual(directx["dlls"], {"dxcompiler.dll": dawn_metadata})
            self.assertEqual(directx["omitted_microsoft_sdk_dlls"], OMITTED_SDK_DLLS)
            self.assertTrue(directx["notice_source"].endswith(DAWN_DXC["source_commit"]))
            for name in directx["files"]:
                original = license_root / "DirectXShaderCompiler" / Path(name).name
                self.assertEqual((package / name).read_bytes(), original.read_bytes())

    def test_ffmpeg_config_must_match_documented_source(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp) / "candidate"
            qt = package / "_internal/PySide6"
            qt.mkdir(parents=True)
            for name in FFMPEG_DLLS:
                (qt / name).write_bytes(b"FFmpeg --enable-gpl\0")
            with self.assertRaisesRegex(ValueError, "FFmpeg build configuration"):
                collect(package, python_prefix=Path(temp))

    def test_changed_openssl_version_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp) / "candidate"
            internal = package / "_internal"
            internal.mkdir(parents=True)
            (internal / "libcrypto-3.dll").write_bytes(b"OpenSSL 3.0.17")
            with patch("collect_windows_notices.metadata.distribution", side_effect=__import__(
                "importlib.metadata", fromlist=["PackageNotFoundError"]).PackageNotFoundError):
                with self.assertRaisesRegex(ValueError, "OpenSSL DLL version changed"):
                    collect(package, python_prefix=Path(temp))


if __name__ == "__main__":
    unittest.main()
