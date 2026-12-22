"""Exercise local build input and archive checks without compiling Windows code."""
import hashlib
import json
import ntpath
import os
from pathlib import Path, PureWindowsPath
import shutil
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import DEFAULT, patch
import warnings
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
import build_windows_exe as exe
import build_windows_local as local
import build_windows_source_bundle as sources
import windows_cef_payload as cef


COMMIT = "0123456789abcdef" * 2 + "01234567"
sha = lambda data: hashlib.sha256(data).hexdigest()


def write(root, name, data):
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target


def write_zip(target, members, comment=b""):
    with zipfile.ZipFile(target, "x") as archive:
        archive.comment = comment
        for name, data in members.items():
            archive.writestr(name, data)
    return target


class LocalWindowsBuildTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.work / "source"

    def helper_fixture(self):
        manifest = {"source_sha256": {}, "files_sha256": {}}
        base = b"notice 1\nnotice 2\nnotice 3\nnotice 4\nactual code\n"
        for name, line in local.MPL_COMMENTS.items():
            manifest["source_sha256"][name] = sha(base.replace(b"\n", b"\r\n"))
            write(self.source, "cef_custom_html_runtime/" + name,
                  base.replace(b"actual code", line + b"\nactual code"))
        manifest["source_sha256"]["src/frame.h"] = sha(b"header\n")
        write(self.source, "cef_custom_html_runtime/src/frame.h", b"header\r\n")
        manifest["files_sha256"][local.PREPARE_RUNTIME] = sha(b"set ACL\r\n")
        write(self.source, "cef_custom_html_runtime/" + local.PREPARE_RUNTIME, b"set ACL\n")
        return manifest

    def test_accepts_the_exact_comments_and_line_endings(self):
        manifest = self.helper_fixture()
        local.verify_helper_sources(self.source, manifest)
        cmake = self.source / "cef_custom_html_runtime/CMakeLists.txt"
        cmake.write_bytes(cmake.read_bytes().replace(b"\n", b"\r\n"))
        local.verify_helper_sources(self.source, manifest)

    def test_rejects_other_changes_to_helper_or_acl(self):
        manifest = self.helper_fixture()
        for name, transform in (
            ("CMakeLists.txt", lambda data: data.replace(b"../LICENSE", b"../COPYING")),
            ("CMakeLists.txt", lambda data: data.replace(b"notice 1", b"notice 0")),
            ("src/crs_cef_osr_helper.cpp", lambda data: data.replace(b"actual code", b"other code")),
            ("src/crs_cef_osr_helper.cpp", lambda data: data.replace(b"\n", b"\r\n", 1)),
            (local.PREPARE_RUNTIME, lambda data: data.replace(b"ACL", b"weak ACL")),
        ):
            with self.subTest(name=name):
                target = self.source / "cef_custom_html_runtime" / name
                original = target.read_bytes()
                target.write_bytes(transform(original))
                with self.assertRaisesRegex(ValueError, "CEF build input"):
                    local.verify_helper_sources(self.source, manifest)
                target.write_bytes(original)
        write(self.source, "cef_custom_html_runtime/src/nested/extra.h", b"new header")
        with self.assertRaisesRegex(ValueError, "source inventory"):
            local.verify_helper_sources(self.source, manifest)

    def test_source_archive_requires_both_checksum_and_git_comment(self):
        archive = write_zip(self.work / "input.zip", {"app.py": b"pass\n"}, COMMIT.encode())
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            local.unpack_source(archive, "0" * 64, COMMIT, self.source)
        with self.assertRaisesRegex(ValueError, "approved commit"):
            local.unpack_source(archive, local.digest(archive), "0" * 40, self.source)
        with_todo = write_zip(self.work / "with-todo.zip", {"TODO.md": b"development notes"}, COMMIT.encode())
        with self.assertRaisesRegex(ValueError, "includes the development TODO"):
            local.unpack_source(with_todo, local.digest(with_todo), COMMIT, self.source)
        self.assertFalse(self.source.exists())
        local.unpack_source(archive, local.digest(archive), COMMIT, self.source)
        self.assertEqual((self.source / "app.py").read_bytes(), b"pass\n")

    def test_rejects_unsafe_windows_entries_before_writing_files(self):
        link = zipfile.ZipInfo("link")
        link.create_system = 3
        link.external_attr = stat.S_IFLNK << 16
        for index, names in enumerate((
            ("../escape",), ("a/CON.txt",), ("a/settings:stream",), ("a/file. ",),
            ("One/a", "one/b"), ("a", "a/nested"), ("a", "a/empty/"),
            ("_internal/Workspace/x",), ("a", "a"), (link,),
        )):
            with self.subTest(entries=names):
                archive_name = self.work / f"invalid-{index}.zip"
                with zipfile.ZipFile(archive_name, "x") as archive:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", UserWarning)
                        for name in names:
                            archive.writestr(name, b"fixture")
                with zipfile.ZipFile(archive_name) as archive:
                    with self.assertRaises(ValueError):
                        local.unpack(archive, self.source)
                self.assertFalse(self.source.exists())

    def test_windows_archive_names_without_legacy_pathlib(self):
        valid_names = {"test Ω/CONSOLE.txt", "COM10.txt", "LPT10.txt", "auxiliary.txt"}
        valid = write_zip(self.work / "valid.zip", dict.fromkeys(valid_names, b"fixture"))
        reserved_names = (
            "AUX", "nested/Nul.txt", "nested/CON .log", "PRN.txt", "CONIN$.log",
            "conout$/", "com9.csv", "nested/COM¹.txt", "LPT1", "LPT²/", "nested/lpt³.data",
        )
        reserved = {
            name: write_zip(self.work / f"reserved-{index}.zip", {name: b"fixture"})
            for index, name in enumerate(reserved_names)
        }
        with patch.object(PureWindowsPath, "is_reserved", create=True,
                          side_effect=AssertionError("legacy pathlib API called")):
            for implementation in (ntpath, SimpleNamespace()):
                has_isreserved = hasattr(implementation, "isreserved")
                with patch.object(local, "ntpath", implementation):
                    with self.subTest(has_isreserved=has_isreserved, valid=True), zipfile.ZipFile(valid) as archive:
                        self.assertEqual(local.archive_members(archive).keys(), valid_names)
                    for name, path in reserved.items():
                        with (
                            self.subTest(has_isreserved=has_isreserved, name=name),
                            zipfile.ZipFile(path) as archive,
                            self.assertRaisesRegex(ValueError, "Invalid or duplicate ZIP member"),
                        ):
                            local.archive_members(archive)

    def test_shared_builder_filters_app_locale_and_records_payload(self):
        for name in exe.DATA_DIRS:
            (self.source / name).mkdir(parents=True)
        for name in (*exe.DATA_FILES, "assets/chi_rho_studio_icon.ico"):
            write(self.source, name, b"fixture")
        version_file = write(self.source, "version.json", json.dumps({
            "name": "Chi Rho Studio", "version": "0.16.0-b.3",
            "channel": "beta", "build_date": "2026-12-22",
        }).encode("utf-8"))
        english = write(self.source, "locales/en-US.json", b"English interface")
        russian = write(self.source, "locales/ru-RU.json", b"Russian interface")
        supplemental = write(self.source, "locales/README.md", b"Locale notes")
        index = write(self.source, "packaging/release_licenses/SHARED_DOCUMENTS.json",
                      b'{"schema": 1, "documents": []}')
        write(index.parent, "SOURCE_AND_REPLACEMENT.md", b"Source: <commit>")
        (self.source / "chi_rho_studio/component_packages/bundled").mkdir(parents=True)
        runtime = self.work / "runtime"
        cef_russian = write(runtime, "locales/ru.pak", b"CEF Russian locale")
        work = self.work / "build"
        package = work / "dist/ChiRhoStudio"

        readbacks = []

        def run(command, **kwargs):
            if command[1:3] == ["-m", "PyInstaller"]:
                resource_path = Path(command[command.index("--version-file") + 1])
                self.assertEqual(resource_path.parent, work)
                generated = resource_path.read_text(encoding="utf-8")
                self.assertIn("filevers=(0, 16, 0, 3)", generated)
                self.assertIn("StringStruct('ProductVersion', '0.16.0-b.3')", generated)
                write(package, "ChiRhoStudio.exe", b"fixture EXE")
                for flag, argument in zip(command, command[1:]):
                    if flag == "--add-data":
                        source, destination = argument.rsplit(os.pathsep, 1)
                        if destination in exe.DATA_DIRS:
                            shutil.copytree(source, package / "_internal" / destination)
                for name in exe.DATA_FILES:
                    write(package / "_internal", name, (self.source / name).read_bytes())
                write(package / "_internal/project_licenses", index.name, index.read_bytes())
            elif command[0] == "powershell" and "-EncodedCommand" in command:
                target = Path(kwargs["env"]["CRS_VERSION_CHECK_EXE"])
                self.assertEqual(target, (package / "ChiRhoStudio.exe").resolve())
                self.assertTrue(target.is_file())
                readbacks.append(target)
                embedded = {
                    "CompanyName": "OSHGP",
                    "FileDescription": "Chi Rho Studio",
                    "FileVersion": "0.16.0-b.3",
                    "InternalName": "ChiRhoStudio",
                    "LegalCopyright": "Copyright (c) 2026 OSHGP and contributors",
                    "OriginalFilename": "ChiRhoStudio.exe",
                    "ProductName": "Chi Rho Studio",
                    "ProductVersion": "0.16.0-b.3",
                    "Comments": "Original CRS application source: MPL 2.0. See licenses and notices.",
                    "FileVersionRaw": "0.16.0.3",
                    "ProductVersionRaw": "0.16.0.3",
                    "IsPreRelease": True,
                }
                return subprocess.CompletedProcess(command, 0, stdout=json.dumps(embedded))
            return subprocess.CompletedProcess(command, 0, stdout="")

        def stage_runtime(runtime, stage, _manifest):
            shutil.copytree(runtime, stage)
            write(stage, cef.MANIFEST, b"{}")
            write(stage, cef.HOSTED_CHECK, b"{}")
            return {}

        with patch.multiple(
            exe, CEF_REQUIRED=(), exclude_unused_virtual_keyboard=DEFAULT,
            exclude_unused_qt_pdf=DEFAULT, exclude_unused_qt_openssl=DEFAULT,
            stage_portable_runtime=DEFAULT, exclude_bundled_vc_runtime=DEFAULT,
            record_hosted_check=DEFAULT, collect_licenses=DEFAULT,
            record_binary_provenance=DEFAULT, verify_portable_runtime=DEFAULT,
        ) as boundaries, patch.object(exe.subprocess, "run", side_effect=run):
            for name in ("exclude_unused_virtual_keyboard", "exclude_unused_qt_pdf",
                         "exclude_bundled_vc_runtime"):
                boundaries[name].return_value = []
            boundaries["exclude_unused_qt_openssl"].return_value = {"files": []}
            boundaries["stage_portable_runtime"].side_effect = stage_runtime
            boundaries["verify_portable_runtime"].return_value = {}
            collector = boundaries["collect_licenses"]
            collector.return_value = {
                "runtime_attributions": {}, "distributions": {}, "python": {"status": "found"}
            }
            self.assertEqual(exe.build(self.source, runtime, work, COMMIT,
                                       {"cef_version": local.CEF_VERSION}, cef_reuse={}), package)
            self.assertEqual(collector.call_args.kwargs.get("license_root"),
                             self.source / "packaging" / "release_licenses")

        self.assertEqual(readbacks, [(package / "ChiRhoStudio.exe").resolve()])
        self.assertEqual((package / "_internal/version.json").read_bytes(), version_file.read_bytes())
        app = json.loads((package / "package-manifest.json").read_text(encoding="utf-8"))
        excluded = "_internal/locales/ru-RU.json"
        self.assertFalse((package / excluded).exists())
        self.assertEqual(russian.read_bytes(), b"Russian interface")
        self.assertEqual(app["excluded_app_data"], [excluded])
        self.assertNotIn(excluded, app["files_sha256"])
        self.assertEqual(app["files_sha256"]["_internal/locales/en-US.json"], cef.digest(english))
        self.assertEqual(app["files_sha256"]["_internal/locales/README.md"], cef.digest(supplemental))
        self.assertEqual(app["files_sha256"][f"{cef.SIDECAR}/locales/ru.pak"], cef.digest(cef_russian))

    def test_reuses_full_runtime_and_binds_both_candidate_archives(self):
        manifest = self.helper_fixture()
        historical = b'{"coverage":"historical hosted software rendering"}'
        runtime_files = {local.PREPARE_RUNTIME: b"set ACL\r\n",
                         "d3dcompiler_47.dll": b"old SDK", "dxil.dll": b"old DXIL",
                         "dxcompiler.dll": b"pinned Dawn"}
        runtime_files.update({f"fixture/{i}.pak": b"resource" for i in range(235)})
        manifest.update(source_commit=local.CEF_COMMIT, cef_version=local.CEF_VERSION,
                        sandbox="bootstrapc", platform="windows64",
                        files_sha256={name: sha(data) for name, data in runtime_files.items()})
        manifest_data = json.dumps(manifest).encode()
        cef_zip = write_zip(self.work / "cef.zip", {
            **runtime_files, cef.MANIFEST: manifest_data, cef.HOSTED_CHECK: historical,
        })
        original = local.digest(cef_zip)
        self.enterContext(patch.object(local, "CEF_ARCHIVE_SHA256", original))
        self.enterContext(patch.object(local, "CEF_MANIFEST_SHA256", sha(manifest_data)))
        self.enterContext(patch.object(local, "CEF_HOSTED_CHECK_SHA256", sha(historical)))
        self.enterContext(patch.object(cef, "OMITTED_SDK_DLLS",
                                      {name: sha(runtime_files[name]) for name in cef.OMITTED_SDK_DLLS}))
        self.enterContext(patch.object(cef, "DAWN_DXC", {**cef.DAWN_DXC, "sha256": sha(b"pinned Dawn")}))
        wrong_zip = write_zip(self.work / "wrong.zip", {"unapproved": b"wrong runtime"})
        with self.assertRaisesRegex(ValueError, "CEF archive SHA-256 mismatch"):
            local.unpack_runtime(wrong_zip, self.work / "wrong", self.source)

        runtime = self.work / "runtime"
        verified, reuse = local.unpack_runtime(cef_zip, runtime, self.source)
        package = self.work / "app"
        sidecar = package / cef.SIDECAR
        sidecar.parent.mkdir(parents=True)
        directx = cef.stage_portable_runtime(runtime, sidecar, verified)
        self.assertFalse((sidecar / cef.HOSTED_CHECK).exists())
        self.assertFalse((sidecar / "dxil.dll").exists())
        self.assertEqual((sidecar / "dxcompiler.dll").read_bytes(), b"pinned Dawn")
        export = write_zip(self.work / "app-input.zip", {
            "packaging/release_licenses/SOURCE_AND_REPLACEMENT.md": sources.FFMPEG_CONFIGURATION.encode(),
        }, COMMIT.encode())
        app_sha = local.digest(export)
        local.unpack_source(export, app_sha, COMMIT, self.work / "exported")
        with patch.object(sources, "SOURCES", ()), patch.object(sources, "RELEASE_SOURCES", ()):
            source_dir = sources.stage_export(self.work / "exported", self.work / "staged-source",
                                              COMMIT, export, app_sha)

        def write_app_manifest():
            write(package, "package-manifest.json", json.dumps({
                "source_commit": COMMIT, "source_archive_sha256": app_sha,
                "cef_reuse": reuse, "cef_directx_payload": directx,
                "runtime_manifest_sha256": local.digest(sidecar / cef.MANIFEST),
                "files_sha256": local.file_hashes(package),
            }).encode())

        def record_report(data):
            write(sidecar, cef.HOSTED_CHECK, data)
            cef.record_hosted_check(sidecar)
            (package / "package-manifest.json").unlink(missing_ok=True)
            write_app_manifest()

        report = {
            "coverage": "local Windows build software rendering; CRS VM acceptance remains pending",
            "osr_two_documents": "passed", "unicode_workspace": "passed", "clean_shutdown": "passed",
            "renderer_restrictions": [
                {"pid": 1234, "integrity_rid": 0, "app_container": False},
                {"pid": 1235, "integrity_rid": 0x2000, "app_container": True},
            ],
        }
        invalid_reports = {
            "historical": historical,
            "coverage only": json.dumps({"coverage": report["coverage"]}).encode(),
            **{key: json.dumps({**report, key: "failed"}).encode()
               for key in ("osr_two_documents", "unicode_workspace", "clean_shutdown")},
            "no renderers": json.dumps({**report, "renderer_restrictions": []}).encode(),
            "malformed renderer": json.dumps({**report, "renderer_restrictions": [{}]}).encode(),
            "unrestricted renderer": json.dumps({
                **report, "renderer_restrictions": [
                    *report["renderer_restrictions"],
                    {"pid": 1236, "integrity_rid": 0x2000, "app_container": False},
                ],
            }).encode(),
        }
        for reason, data in invalid_reports.items():
            with self.subTest(reason=reason):
                record_report(data)
                invalid = self.work / "rejected-candidates"
                with self.assertRaisesRegex(ValueError, "fresh verification"):
                    local.archive_candidates(package, source_dir, invalid, COMMIT, app_sha, reuse)
                self.assertFalse(invalid.exists())
        record_report(json.dumps(report).encode())
        output = self.work / "candidates"
        local.archive_candidates(package, source_dir, output, COMMIT, app_sha, reuse)
        with zipfile.ZipFile(output / f"CRS-source-windows64-{COMMIT}.zip") as archive:
            self.assertEqual(archive.read(f"ChiRhoStudio-app-{COMMIT}.zip"), export.read_bytes())
        with zipfile.ZipFile(output / f"CRS-portable-windows64-{COMMIT}.zip") as archive:
            app = json.loads(archive.read("package-manifest.json"))
            runtime_record = json.loads(archive.read(f"{cef.SIDECAR}/{cef.MANIFEST}"))
            self.assertEqual(app["source_commit"], COMMIT)
            self.assertEqual(runtime_record["source_commit"], local.CEF_COMMIT)
        self.assertEqual(local.digest(cef_zip), original)
