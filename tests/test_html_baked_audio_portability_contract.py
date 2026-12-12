"""Baked HTML audio capability survives plan restore without portable approval."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from chi_rho_studio.html_security import build_html_security_review
from chi_rho_studio.media_library import (
    MediaLibrary,
    html_media_audio_capable,
    html_scene_manifest_declares_audio,
)
from chi_rho_studio.service_plans import _apply_media_record


manifest = {
    "controls": [
        {
            "type": "group",
            "controls": [{"type": "audio", "id": "music"}],
        }
    ]
}
assert html_scene_manifest_declares_audio(manifest)
assert not html_scene_manifest_declares_audio(
    {"controls": [{"type": "text", "id": "heading"}]}
)


class StubLibrary:
    @staticmethod
    def source_url(_record: dict) -> str:
        return "/user-assets/guest/announcement/index.html"


baked = {
    "id": "announcements-baked",
    "kind": "html",
    "source": {
        "type": "local_html",
        "root": "items/announcements-baked",
        "entry_point": "index.html",
    },
    "crs_scene_bake": {"assets": {}},
    "html_audio_capable": True,
}
assert html_media_audio_capable(baked)

occurrence = {
    "html_audio_allowed": False,
    "video_muted": True,
    "video_output_volume": 37,
}
_apply_media_record(occurrence, baked, StubLibrary())
assert occurrence["html_audio_allowed"] is True
assert occurrence["video_muted"] is True
assert occurrence["video_output_volume"] == 37

# Older plans did not carry a capability marker. Preserve audio on a Bake
# that actually includes a baked audio asset.
old_bake = dict(baked)
old_bake.pop("html_audio_capable")
old_bake["crs_scene_bake"] = {
    "assets": {"scene.audio." + "a" * 64: {}}
}
assert html_media_audio_capable(old_bake)
assert not html_media_audio_capable(
    dict(old_bake, html_audio_capable=False)
)

with TemporaryDirectory() as temporary:
    root = Path(temporary)
    source = root / "package"
    source.mkdir()
    entry = source / "index.html"
    entry.write_text("<!doctype html><title>Audio</title>", encoding="utf-8")

    checksum = "a" * 64
    review = build_html_security_review(
        checksum,
        {
            "external_resource_origins": [],
            "external_embed_origins": [],
            "local_file_directories": [],
        },
    )
    review["approvals"]["audio"] = True
    ordinary = {
        "id": "ordinary",
        "kind": "html",
        "package_checksum_sha256": checksum,
        "html_security_review": review,
    }
    assert html_media_audio_capable(ordinary)

    # Importing a foreign plan discards its old approval, then creates a
    # review for this workstation. The saved queue flag must not bypass it.
    library = MediaLibrary(root / "guest")
    restored = library.import_packaged_html(entry, metadata=ordinary)
    assert not html_media_audio_capable(restored)
    foreign_occurrence = {"html_audio_allowed": True}
    _apply_media_record(foreign_occurrence, restored, library)
    assert foreign_occurrence["html_audio_allowed"] is False

print("HTML baked audio portability contract tests passed.")
