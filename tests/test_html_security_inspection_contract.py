from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from chi_rho_studio.html_security import (
    HtmlSecurityInspectionError,
    html_security_review_status,
    inspect_html_security_tree,
)


with TemporaryDirectory() as temporary:
    root = Path(temporary)

    scene = root / "scene"
    scene.mkdir()

    (scene / "index.html").write_text(
        """
<!doctype html>
<html>
<head>
    <link rel="stylesheet" href="https://styles.example/site.css">
    <script src="https://cdn.example/player.js"></script>
    <style>
        body {
            background:
                url("https://images.example/background.jpg");
        }
    </style>
</head>
<body>
    <iframe src="https://www.youtube.com/embed/example"></iframe>
    <input type="file">

    <a href="next.html">Next page</a>
    <a href="https://example.com" target="_blank">Popup</a>

    <script>
        fetch("https://api.example/data");
        fetch(runtimeUrl);

        navigator.sendBeacon(
            "https://telemetry.example/collect",
            "test"
        );

        window.location = "/another-page.html";
    </script>
</body>
</html>
""",
        encoding="utf-8",
    )

    (scene / "site.css").write_text(
        """
@import "https://fonts.example/fonts.css";

.logo {
    background-image:
        url(https://assets.example/logo.png);
}
""",
        encoding="utf-8",
    )

    (scene / "app.js").write_text(
        """
const socket = new WebSocket(
    "wss://socket.example/service"
);

window.open("https://popup.example");
""",
        encoding="utf-8",
    )

    detected = inspect_html_security_tree(
        scene,
        "index.html",
    )

    assert detected == {
        "external_resource_access": True,
        "external_resource_origins": [
            "https://api.example",
            "https://assets.example",
            "https://cdn.example",
            "https://fonts.example",
            "https://images.example",
            "https://styles.example",
            "https://telemetry.example",
            "wss://socket.example",
        ],
        "external_embed_access": True,
        "external_embed_origins": [
            "https://www.youtube.com",
        ],
        "local_file_directories": [],
        "missing_local_resources": [],
        "file_chooser": True,
        "popup": True,
        "top_level_navigation": True,
    }

    # Dynamic network use must still require approval even when CRS cannot
    # statically name the destination.
    dynamic = root / "dynamic"
    dynamic.mkdir()

    (dynamic / "index.html").write_text(
        """
<!doctype html>
<script>
    fetch(destinationChosenAtRuntime);
</script>
""",
        encoding="utf-8",
    )

    dynamic_detected = (
        inspect_html_security_tree(
            dynamic,
            "index.html",
        )
    )

    assert dynamic_detected[
        "external_resource_access"
    ] is True

    assert dynamic_detected[
        "external_resource_origins"
    ] == []

    media = {
        "kind": "html",
        "package_checksum_sha256": "a" * 64,
        "html_security_review": {
            "schema": "chi-rho-studio.html-security-review",
            "version": 1,
            "content_checksum_sha256": "a" * 64,
            "detected": dynamic_detected,
            "approvals": {
                "audio": False,
                "external_resources": False,
                "external_embeds": False,
                "local_file_directories": [],
            },
        },
    }

    assert (
        html_security_review_status(media)
        == "needs_approval"
    )

    # Ordinary local references alone do not require external approval.
    local = root / "local"
    local.mkdir()

    (local / "index.html").write_text(
        """
<!doctype html>
<link rel="stylesheet" href="style.css">
<img src="image.png">
<iframe src="local-frame.html"></iframe>
<a href="#section">Jump</a>
""",
        encoding="utf-8",
    )

    (local / "style.css").write_text(
        "body { color: white; }",
        encoding="utf-8",
    )
    (local / "image.png").write_bytes(b"image")
    (local / "local-frame.html").write_text(
        "<!doctype html><h1>Local frame</h1>",
        encoding="utf-8",
    )

    local_detected = (
        inspect_html_security_tree(
            local,
            "index.html",
        )
    )

    assert local_detected == {
        "external_resource_access": False,
        "external_resource_origins": [],
        "external_embed_access": False,
        "external_embed_origins": [],
        "local_file_directories": [],
        "missing_local_resources": [],
        "file_chooser": False,
        "popup": False,
        "top_level_navigation": False,
    }

    # Statically resolvable package-local resources report files that are
    # referenced but absent from the managed HTML tree.
    missing_local = root / "missing-local"
    missing_local.mkdir()
    (missing_local / "assets").mkdir()
    (missing_local / "assets" / "present.js").write_text(
        "document.title = 'Present';",
        encoding="utf-8",
    )
    (missing_local / "index.html").write_text(
        """
<!doctype html>
<script src="assets/present.js"></script>
<script src="assets/missing.js"></script>
""",
        encoding="utf-8",
    )

    missing_local_detected = inspect_html_security_tree(
        missing_local,
        "index.html",
    )

    assert missing_local_detected[
        "missing_local_resources"
    ] == [
        "assets/missing.js",
    ]

    assert missing_local_detected[
        "local_file_directories"
    ] == []

    assert missing_local_detected[
        "external_resource_origins"
    ] == []

    # HTML references use the first base href, including inline CSS and JS.
    based = root / "based"
    assets = based / "assets"
    assets.mkdir(parents=True)
    (assets / "app.js").write_text(
        "document.title = 'Present';",
        encoding="utf-8",
    )
    (assets / "background.png").write_bytes(b"image")
    (assets / "data.json").write_text("{}", encoding="utf-8")
    (based / "index.html").write_text(
        """
<!doctype html>
<base href="assets/">
<script src="app.js"></script>
<style>body { background: url(background.png); }</style>
<script>fetch("data.json");</script>
""",
        encoding="utf-8",
    )

    based_detected = inspect_html_security_tree(based, "index.html")
    assert based_detected["missing_local_resources"] == []
    assert based_detected["external_resource_origins"] == []
    assert based_detected["local_file_directories"] == []

    (based / "index.html").write_text(
        """
<!doctype html>
<base href="assets/">
<script src="app.js"></script>
<script src="missing.js"></script>
""",
        encoding="utf-8",
    )
    based_missing = inspect_html_security_tree(based, "index.html")
    assert based_missing["missing_local_resources"] == [
        "assets/missing.js",
    ]

    # A base URL sets resolution; it is not fetched by itself.
    (based / "index.html").write_text(
        '<!doctype html><base href="unused/"><p>Text</p>',
        encoding="utf-8",
    )
    based_without_assets = inspect_html_security_tree(based, "index.html")
    assert based_without_assets["missing_local_resources"] == []

    # A web base changes relative requests even when a matching local file
    # exists. The import preflight must report that web origin.
    web_based = root / "web-based"
    web_based.mkdir()
    (web_based / "app.js").write_text("", encoding="utf-8")
    (web_based / "frame.html").write_text("", encoding="utf-8")
    (web_based / "index.html").write_text(
        """
<!doctype html>
<base href="https://remote.example/assets/">
<script src="app.js"></script>
<iframe src="frame.html"></iframe>
""",
        encoding="utf-8",
    )
    web_detected = inspect_html_security_tree(web_based, "index.html")
    assert web_detected["external_resource_origins"] == [
        "https://remote.example",
    ]
    assert web_detected["external_embed_origins"] == [
        "https://remote.example",
    ]
    assert web_detected["missing_local_resources"] == []

    # Explicit filesystem URLs require directory-scoped operator approval.
    local_file_scene = root / "local-file"
    local_file_scene.mkdir()

    home_audio = (
        Path.home()
        / "Downloads"
        / "example"
        / "audio"
        / "test.wav"
    )

    (local_file_scene / "index.html").write_text(
        f"""
<!doctype html>
<audio src="{home_audio.as_uri()}"></audio>
""",
        encoding="utf-8",
    )

    local_file_detected = (
        inspect_html_security_tree(
            local_file_scene,
            "index.html",
        )
    )

    assert local_file_detected[
        "local_file_directories"
    ] == [
        "~/Downloads/example/audio",
    ]

    assert local_file_detected[
        "external_resource_access"
    ] is False

    # References may move around inside the managed tree without permission.
    # A relative path that escapes the managed root becomes a scoped local-file
    # request.
    relative_scene = root / "relative"
    pages = relative_scene / "pages"
    audio = relative_scene / "audio"

    pages.mkdir(parents=True)
    audio.mkdir()

    (pages / "page.html").write_text(
        """
<!doctype html>
<audio src="../audio/inside.wav"></audio>
<audio src="../../outside/audio/outside.wav"></audio>
""",
        encoding="utf-8",
    )

    relative_detected = (
        inspect_html_security_tree(
            relative_scene,
            "pages/page.html",
        )
    )

    assert relative_detected[
        "local_file_directories"
    ] == [
        (
            root
            / "outside"
            / "audio"
        ).resolve().as_posix(),
    ]

    try:
        inspect_html_security_tree(
            local,
            "../outside.html",
        )
    except HtmlSecurityInspectionError:
        pass
    else:
        raise AssertionError(
            "Inspection accepted an entry point outside its root"
        )


print("HTML security inspection contract tests passed.")
