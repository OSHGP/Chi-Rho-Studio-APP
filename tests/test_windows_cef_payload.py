"""Exercise the portable CEF filter and upload guard without Windows binaries."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
import windows_cef_payload as payload


class PortableCefPayloadTests(unittest.TestCase):
    def setUp(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.runtime = work / "input"
        self.runtime.mkdir()
        self.package = work / "APP"
        self.stage = self.package / payload.SIDECAR
        sdk = {name: f"fixture SDK {name}".encode() for name in payload.OMITTED_SDK_DLLS}
        dawn = b"fixture Dawn compiler"
        self.excluded_bytes = next(iter(sdk.values()))
        self.excluded = {name: sha256(data).hexdigest() for name, data in sdk.items()}
        self.dawn = {**payload.DAWN_DXC, "sha256": sha256(dawn).hexdigest()}
        self.enterContext(patch.object(payload, "OMITTED_SDK_DLLS", self.excluded))
        self.enterContext(patch.object(payload, "DAWN_DXC", self.dawn))
        for name, data in {**sdk, "dxcompiler.dll": dawn, "libcef.dll": b"CEF",
                           "locales/en-US.pak": b"locale"}.items():
            self.write(self.runtime, name, data)
        self.manifest = {"cef_version": "test", "source_commit": "fixture",
                         "files_sha256": payload.file_hashes(self.runtime)}
        self.write(self.runtime, payload.MANIFEST, json.dumps(self.manifest).encode())
        self.write(self.runtime, payload.HOSTED_CHECK, b"original runtime check")

    @staticmethod
    def write(root, member, data):
        path = root / member
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def stage_and_seal(self):
        report = payload.stage_portable_runtime(self.runtime, self.stage, self.manifest)
        self.assertFalse((self.stage / payload.HOSTED_CHECK).exists())
        self.write(self.stage, payload.HOSTED_CHECK, b"new portable runtime check")
        payload.record_hosted_check(self.stage)
        return report

    def test_omits_only_pinned_sdk_files_and_rebuilds_sidecar_manifest(self):
        original = payload.file_hashes(self.runtime)
        report = self.stage_and_seal()
        self.assertEqual(payload.file_hashes(self.runtime), original)
        files = payload.file_hashes(self.stage)
        for name, digest in original.items():
            if name in self.excluded:
                self.assertNotIn(name, files)
            elif name not in (payload.MANIFEST, payload.HOSTED_CHECK):
                self.assertEqual(files[name], digest)
        staged_manifest = json.loads((self.stage / payload.MANIFEST).read_text())
        self.assertEqual(staged_manifest["source_commit"], self.manifest["source_commit"])
        self.assertEqual(staged_manifest["files_sha256"], {
            name: digest for name, digest in files.items() if name != payload.MANIFEST
        })
        self.assertEqual(report["input_runtime_manifest_sha256"], original[payload.MANIFEST])
        self.assertEqual(report["omitted_microsoft_sdk_dlls"], self.excluded)
        self.assertEqual(report["retained_dawn_dxc"]["sha256"], files["dxcompiler.dll"])
        self.assertEqual(payload.verify_portable_runtime(self.package,
                                                        payload.file_hashes(self.package)), report)

    def test_invalid_runtime_inventory_is_rejected_before_staging(self):
        self.write(self.runtime, "unlisted.dll", b"extra")
        with self.assertRaisesRegex(ValueError, "Input CEF runtime inventory"):
            payload.stage_portable_runtime(self.runtime, self.stage, self.manifest)
        self.assertFalse(self.stage.exists())

    def test_changed_input_hash_fails_even_with_matching_input_manifest(self):
        path = self.write(self.runtime, "dxil.dll", b"unexpected SDK binary")
        self.manifest["files_sha256"]["dxil.dll"] = payload.digest(path)
        self.write(self.runtime, payload.MANIFEST, json.dumps(self.manifest).encode())
        with self.assertRaisesRegex(ValueError, "Pinned input CEF DirectX binaries changed"):
            payload.stage_portable_runtime(self.runtime, self.stage, self.manifest)
        self.assertFalse(self.stage.exists())

    def test_final_guard_rejects_reintroduction_by_name_or_known_bytes(self):
        self.stage_and_seal()
        for name, data in (("_internal/PySide6/D3DCompiler_47.DLL", b"different SDK bytes"),
                           ("_internal/DXIL.dll", b"different version"),
                           ("_internal/renamed.dll", self.excluded_bytes),
                           (payload.SIDECAR + "/dxil.dll", b"unexpected SDK copy")):
            with self.subTest(member=name):
                unexpected = self.write(self.package, name, data)
                with self.assertRaisesRegex(ValueError, "Excluded Microsoft DirectX DLL"):
                    payload.verify_portable_runtime(self.package, payload.file_hashes(self.package))
                unexpected.unlink()

    def test_final_guard_rejects_change_after_staging(self):
        self.stage_and_seal()
        (self.stage / "libcef.dll").write_bytes(b"different CEF")
        with self.assertRaisesRegex(ValueError, "does not match the manifest"):
            payload.verify_portable_runtime(self.package, payload.file_hashes(self.package))

    def test_final_guard_rejects_replacement_dawn_even_if_manifest_matches(self):
        self.stage_and_seal()
        (self.stage / "dxcompiler.dll").write_bytes(b"another compiler")
        path = self.stage / payload.MANIFEST
        manifest = json.loads(path.read_text())
        manifest["files_sha256"]["dxcompiler.dll"] = payload.digest(self.stage / "dxcompiler.dll")
        path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "Pinned Dawn dxcompiler.dll missing or changed"):
            payload.verify_portable_runtime(self.package, payload.file_hashes(self.package))


if __name__ == "__main__":
    unittest.main()
