from __future__ import annotations

import base64
import copy
import hashlib
import json
import tempfile
from pathlib import Path

from chi_rho_studio.html_scene_artifact import (
    BAKED_SCENE_BOOTSTRAP_ATTRIBUTE,
    HtmlSceneArtifactError,
    build_html_scene_baked_entry,
    build_html_scene_baked_tree,
    materialize_html_scene_bake_assets,
)
from chi_rho_studio.html_scene_bake import (
    build_html_scene_bake_snapshot,
)
from chi_rho_studio.html_scene_manifest import (
    load_html_scene_manifest,
)
from chi_rho_studio.html_scene_state import (
    CRS_SCENE_STATE_MESSAGE_TYPE,
    CRS_SCENE_STATE_SCHEMA,
    CRS_SCENE_STATE_VERSION,
)


CHECKSUM = "D4" * 32

snapshot = build_html_scene_bake_snapshot(
    package_checksum_sha256=CHECKSUM,
    entry_point="index.html",
    controls={
        "headline": "Sunday Worship",
        "show_phone": True,
        "opacity": 0.65,
    },
    resolved_uses={
        "church.name": "Example Church",
        "theme.accent": "#C3A15C",
    },
)

source = """<!doctype html>
<html>
<head>
  <title>Source scene</title>
</head>
<body>
  <main id="scene"></main>
  <script>
    window.addEventListener("message", (event) => {
      if (event.data?.type === "chi-rho-scene-state") {
        window.receivedSceneState = event.data;
      }
    });
  </script>
</body>
</html>
"""

source_before = str(source)
snapshot_before = copy.deepcopy(snapshot)

baked = build_html_scene_baked_entry(
    source,
    snapshot,
)

# Artifact construction is pure.
assert source == source_before
assert snapshot == snapshot_before

# Existing author HTML/JavaScript survives.
assert '<main id="scene"></main>' in baked
assert 'window.addEventListener("message"' in baked

# The bootstrap is inserted into the document before </body>.
marker = f"<script {BAKED_SCENE_BOOTSTRAP_ATTRIBUTE}>"
assert baked.count(marker) == 1
assert baked.index(marker) < baked.casefold().index("</body>")

# Baked delivery uses the same canonical B1 public state object.
expected_state = {
    "type": CRS_SCENE_STATE_MESSAGE_TYPE,
    "schema": CRS_SCENE_STATE_SCHEMA,
    "version": CRS_SCENE_STATE_VERSION,
    "controls": {
        "headline": "Sunday Worship",
        "show_phone": True,
        "opacity": 0.65,
    },
    "resolved_uses": {
        "church.name": "Example Church",
        "theme.accent": "#C3A15C",
    },
}
serialized = json.dumps(
    expected_state,
    ensure_ascii=False,
    separators=(",", ":"),
)

assert f"const sceneState = {serialized};" in baked

# Ordinary baked playback does not depend on the parent CRS renderer or an API.
bootstrap = baked.split(marker, 1)[1].split("</script>", 1)[0]

assert 'window.postMessage(sceneState, "*");' in bootstrap
assert "parent.postMessage" not in bootstrap
assert "fetch(" not in bootstrap
assert "/api/" not in bootstrap
assert "crs_scene_state" not in bootstrap

# Delivery occurs after load. setTimeout moves the actual postMessage to the
# next task so other window load handlers can finish before fixed state arrives.
assert (
    'window.addEventListener("load", deliverAfterLoad, {once: true});'
    in bootstrap
)
assert "setTimeout(deliverSceneState, 0);" in bootstrap

# Scene-controlled text cannot break out of the inline bootstrap script.
unsafe_snapshot = build_html_scene_bake_snapshot(
    package_checksum_sha256=CHECKSUM,
    entry_point="index.html",
    controls={
        "headline": "</script><script>window.bad = true</script>",
    },
)

unsafe_baked = build_html_scene_baked_entry(
    "<!doctype html><body></body>",
    unsafe_snapshot,
)

unsafe_bootstrap = unsafe_baked.split(
    f"<script {BAKED_SCENE_BOOTSTRAP_ATTRIBUTE}>",
    1,
)[1].split("</script>", 1)[0]

assert "</script><script>window.bad" not in unsafe_bootstrap
assert r"\u003c/script\u003e" in unsafe_bootstrap

# Literal closing-tag text inside author JavaScript must not become the
# insertion point. Use the final document closing tag instead.
closing_tag_literal = build_html_scene_baked_entry(
    """<!doctype html>
<html>
<body>
<script>
  const example = "</body>";
</script>
<main>Actual document content</main>
</body>
</html>
""",
    snapshot,
)
literal_marker_index = closing_tag_literal.index(marker)
literal_text_index = closing_tag_literal.index('const example = "</body>";')
actual_content_index = closing_tag_literal.index(
    "<main>Actual document content</main>"
)
assert literal_text_index < actual_content_index < literal_marker_index
assert literal_marker_index < closing_tag_literal.rfind("</body>")


# Documents without a body still receive one deterministic bootstrap.
bodyless = build_html_scene_baked_entry(
    "<!doctype html><html><head></head></html>",
    snapshot,
)
assert bodyless.count(marker) == 1
assert bodyless.index(marker) < bodyless.casefold().index("</html>")

fragment = build_html_scene_baked_entry(
    "<main>Fragment</main>",
    snapshot,
)
assert fragment.count(marker) == 1
assert fragment.startswith("<main>Fragment</main>")

# Entry source must be textual.
try:
    build_html_scene_baked_entry(
        None,  # type: ignore[arg-type]
        snapshot,
    )
except HtmlSceneArtifactError:
    pass
else:
    raise AssertionError(
        "Non-text baked HTML source was accepted."
    )


# Workspace-owned Church logo becomes a Bake-owned, content-addressed asset.
with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    user_assets = root / "user-assets"
    artifact_root = root / "artifact"

    user_assets.mkdir()
    artifact_root.mkdir()

    logo_bytes = b"\x89PNG\r\n\x1a\nCRS-test-logo"
    logo_source = user_assets / "church_logo.png"
    logo_source.write_bytes(logo_bytes)

    logo_snapshot = build_html_scene_bake_snapshot(
        package_checksum_sha256=CHECKSUM,
        entry_point="slides/index.html",
        resolved_uses={
            "church.name": "Example Church",
            "church.logo": "/user-assets/church_logo.png",
        },
    )
    logo_snapshot_before = copy.deepcopy(logo_snapshot)

    portable_logo_snapshot = materialize_html_scene_bake_assets(
        logo_snapshot,
        user_assets_dir=user_assets,
        artifact_root=artifact_root,
    )

    # Materialization does not mutate the pre-artifact Bake snapshot.
    assert logo_snapshot == logo_snapshot_before

    logo_checksum = hashlib.sha256(logo_bytes).hexdigest()
    relative_logo = (
        f"crs-bake-assets/church-logo-{logo_checksum}.png"
    )
    package_logo = f"slides/{relative_logo}"

    assert portable_logo_snapshot["resolved_uses"]["church.logo"] == (
        relative_logo
    )
    assert portable_logo_snapshot["assets"] == {
        "church.logo": {
            "package_path": package_logo,
            "checksum_sha256": logo_checksum,
            "mime_type": "image/png",
        }
    }
    assert (artifact_root / package_logo).read_bytes() == logo_bytes

    # The baked bootstrap resolves the portable entry-relative asset using
    # document.location.href, so an author <base> element cannot redirect it.
    baked_with_logo = build_html_scene_baked_entry(
        """<!doctype html>
<html>
<head><base href="https://example.invalid/"></head>
<body></body>
</html>
""",
        portable_logo_snapshot,
    )
    logo_bootstrap = baked_with_logo.split(
        f"<script {BAKED_SCENE_BOOTSTRAP_ATTRIBUTE}>",
        1,
    )[1].split("</script>", 1)[0]

    assert 'const assetUses = ["church.logo"];' in logo_bootstrap
    assert (
        "new URL(value, document.location.href).href"
        in logo_bootstrap
    )
    assert "document.baseURI" not in logo_bootstrap
    assert "/user-assets/church_logo.png" not in logo_bootstrap

    # Draft preview data URLs are also materialized into the artifact tree.
    data_logo = (
        "data:image/png;base64,"
        + base64.b64encode(logo_bytes).decode("ascii")
    )
    data_snapshot = build_html_scene_bake_snapshot(
        package_checksum_sha256=CHECKSUM,
        entry_point="index.html",
        resolved_uses={
            "church.logo": data_logo,
        },
    )

    data_portable = materialize_html_scene_bake_assets(
        data_snapshot,
        user_assets_dir=user_assets,
        artifact_root=artifact_root,
    )

    assert data_portable["resolved_uses"]["church.logo"] == (
        relative_logo
    )
    assert data_portable["assets"]["church.logo"][
        "checksum_sha256"
    ] == logo_checksum

    # Missing, escaping, remote, or unsupported Church logos fail at Bake
    # artifact materialization instead of surviving into live presentation.
    invalid_logo_values = (
        "/user-assets/missing.png",
        "/user-assets/../outside.png",
        "https://example.invalid/logo.png",
        "/some/arbitrary/local/path.png",
        "data:text/plain;base64,SGVsbG8=",
    )

    for invalid_logo in invalid_logo_values:
        invalid_snapshot = build_html_scene_bake_snapshot(
            package_checksum_sha256=CHECKSUM,
            entry_point="index.html",
            resolved_uses={
                "church.logo": invalid_logo,
            },
        )

        try:
            materialize_html_scene_bake_assets(
                invalid_snapshot,
                user_assets_dir=user_assets,
                artifact_root=artifact_root,
            )
        except HtmlSceneArtifactError:
            pass
        else:
            raise AssertionError(
                f"Non-portable Church logo was accepted: "
                f"{invalid_logo!r}"
            )

# Scenes without required external assets remain unchanged except for normal
# canonical Bake normalization.
no_asset_snapshot = build_html_scene_bake_snapshot(
    package_checksum_sha256=CHECKSUM,
    entry_point="index.html",
    resolved_uses={
        "church.name": "Example Church",
    },
)

with tempfile.TemporaryDirectory() as temporary:
    artifact_root = Path(temporary)
    no_asset_result = materialize_html_scene_bake_assets(
        no_asset_snapshot,
        user_assets_dir=artifact_root / "unused-user-assets",
        artifact_root=artifact_root,
    )

assert no_asset_result == no_asset_snapshot



# ---------------------------------------------------------------------------
# C2C — one editable CRS tree becomes a separate ordinary baked HTML tree.
# ---------------------------------------------------------------------------

def tree_checksum(root: Path) -> str:
    digest = hashlib.sha256()
    root = root.resolve()

    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue

        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)

        with path.open("rb") as handle:
            for chunk in iter(
                lambda: handle.read(1024 * 1024),
                b"",
            ):
                digest.update(chunk)

    return digest.hexdigest()


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)

    source_root = root / "source"
    source_entry_dir = source_root / "slides"
    source_entry_dir.mkdir(parents=True)

    source_html = """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <h1 id="title">CRS Bake Test</h1>
  <img id="church-logo">
  <script>
    window.addEventListener("message", (event) => {
      if (event.data?.type !== "chi-rho-scene-state") return;
      document.querySelector("#title").textContent =
        event.data.controls.heading;
      document.querySelector("#church-logo").src =
        event.data.resolved_uses["church.logo"];
    });
  </script>
</body>
</html>
"""

    source_entry = source_entry_dir / "index.html"
    source_entry.write_text(
        source_html,
        encoding="utf-8",
    )

    source_css = source_entry_dir / "style.css"
    source_css.write_text(
        "body { font-family: sans-serif; }\n",
        encoding="utf-8",
    )

    source_asset = source_root / "existing.txt"
    source_asset.write_text(
        "ordinary source-tree asset\n",
        encoding="utf-8",
    )

    manifest = {
        "schema": "chi-rho-studio.scene",
        "version": 1,
        "uses": [
            "church.name",
            "church.logo",
            "theme.primary",
        ],
        "controls": [
            {
                "id": "heading",
                "type": "text",
                "label": "Heading",
                "default": "Bake Test",
            }
        ],
    }
    source_manifest = source_root / "crs-scene.json"
    source_manifest.write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8",
    )

    user_assets = root / "user-assets"
    user_assets.mkdir()
    logo_bytes = b"\x89PNG\r\n\x1a\nwhole-tree-logo"
    (user_assets / "church_logo.png").write_bytes(
        logo_bytes
    )

    source_checksum = tree_checksum(source_root)
    original_source_html = source_entry.read_bytes()
    original_source_manifest = source_manifest.read_bytes()

    tree_snapshot = build_html_scene_bake_snapshot(
        package_checksum_sha256=source_checksum,
        entry_point="slides/index.html",
        controls={
            "heading": "Foundation Bake Test",
        },
        resolved_uses={
            "church.name": "Anytown Church",
            "church.logo": "/user-assets/church_logo.png",
            "theme.primary": "#123456",
        },
    )

    artifact_root = root / "baked-artifact"

    portable_tree_snapshot = build_html_scene_baked_tree(
        source_root,
        tree_snapshot,
        user_assets_dir=user_assets,
        artifact_root=artifact_root,
    )

    # Editable source is untouched.
    assert source_entry.read_bytes() == original_source_html
    assert source_manifest.read_bytes() == original_source_manifest
    assert tree_checksum(source_root) == source_checksum

    # The baked tree is a separate ordinary HTML tree.
    assert artifact_root.is_dir()
    assert not (artifact_root / "crs-scene.json").exists()
    assert load_html_scene_manifest(artifact_root) is None

    assert (
        artifact_root / "slides" / "style.css"
    ).read_text(encoding="utf-8") == (
        "body { font-family: sans-serif; }\n"
    )
    assert (
        artifact_root / "existing.txt"
    ).read_text(encoding="utf-8") == (
        "ordinary source-tree asset\n"
    )

    baked_entry = artifact_root / "slides" / "index.html"
    baked_html = baked_entry.read_text(encoding="utf-8")

    assert BAKED_SCENE_BOOTSTRAP_ATTRIBUTE in baked_html
    assert baked_html.count(
        BAKED_SCENE_BOOTSTRAP_ATTRIBUTE
    ) == 1
    assert "Foundation Bake Test" in baked_html
    assert "Anytown Church" in baked_html
    assert "/user-assets/church_logo.png" not in baked_html

    logo_asset = portable_tree_snapshot[
        "assets"
    ]["church.logo"]
    assert logo_asset["package_path"].startswith(
        "slides/crs-bake-assets/"
    )
    assert (
        artifact_root / logo_asset["package_path"]
    ).read_bytes() == logo_bytes

    assert portable_tree_snapshot[
        "resolved_uses"
    ]["church.logo"].startswith(
        "crs-bake-assets/"
    )

    # No Bake-owned file was added to the editable source tree.
    assert not (
        source_entry_dir / "crs-bake-assets"
    ).exists()

    # A stale Bake snapshot cannot be applied to a changed source tree.
    stale_source = root / "stale-source"
    stale_source.mkdir()
    (stale_source / "index.html").write_text(
        "<html><body>before</body></html>",
        encoding="utf-8",
    )
    (stale_source / "crs-scene.json").write_text(
        json.dumps(
            {
                "schema": "chi-rho-studio.scene",
                "version": 1,
                "uses": [],
                "controls": [],
            }
        ),
        encoding="utf-8",
    )

    stale_checksum = tree_checksum(stale_source)
    stale_snapshot = build_html_scene_bake_snapshot(
        package_checksum_sha256=stale_checksum,
        entry_point="index.html",
    )

    (stale_source / "index.html").write_text(
        "<html><body>after</body></html>",
        encoding="utf-8",
    )

    stale_target = root / "stale-target"

    try:
        build_html_scene_baked_tree(
            stale_source,
            stale_snapshot,
            user_assets_dir=user_assets,
            artifact_root=stale_target,
        )
    except HtmlSceneArtifactError:
        pass
    else:
        raise AssertionError(
            "Changed CRS source tree was baked from a stale snapshot."
        )

    assert not stale_target.exists()

    # An already-ordinary HTML tree cannot be mistaken for an editable
    # CRS source merely because a caller has a syntactically valid snapshot.
    ordinary_source = root / "ordinary-source"
    ordinary_source.mkdir()
    (ordinary_source / "index.html").write_text(
        "<html><body>ordinary</body></html>",
        encoding="utf-8",
    )

    ordinary_snapshot = build_html_scene_bake_snapshot(
        package_checksum_sha256=tree_checksum(
            ordinary_source
        ),
        entry_point="index.html",
    )
    ordinary_target = root / "ordinary-target"

    try:
        build_html_scene_baked_tree(
            ordinary_source,
            ordinary_snapshot,
            user_assets_dir=user_assets,
            artifact_root=ordinary_target,
        )
    except HtmlSceneArtifactError:
        pass
    else:
        raise AssertionError(
            "Ordinary HTML without a CRS manifest was accepted as "
            "an editable Bake source."
        )

    assert not ordinary_target.exists()

    # Bake never overwrites an existing destination tree.
    occupied_target = root / "occupied-target"
    occupied_target.mkdir()
    marker = occupied_target / "keep.txt"
    marker.write_text(
        "do not replace\n",
        encoding="utf-8",
    )

    try:
        build_html_scene_baked_tree(
            source_root,
            tree_snapshot,
            user_assets_dir=user_assets,
            artifact_root=occupied_target,
        )
    except HtmlSceneArtifactError:
        pass
    else:
        raise AssertionError(
            "Bake overwrote an existing artifact destination."
        )

    assert marker.read_text(encoding="utf-8") == "do not replace\n"


print("CRS HTML baked-entry artifact contract tests passed.")
