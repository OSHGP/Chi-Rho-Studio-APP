"""Package vocabulary, origin resource boundaries, and opt-in routing."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chi_rho_studio.component_html import package_snapshot, resolve_html
from chi_rho_studio.component_worker import ComponentWorkers
from chi_rho_studio.component_html import HTMLOrigin
from chi_rho_studio.template_manager import TemplateManager


class HTMLBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "backgrounds" / "test.html-css"
        self.home.mkdir(parents=True)
        self.manifest = {"format_version": 1, "package_type": "background", "id": "test.html-css",
                         "name": "HTML CSS Test", "render_mode": "html_css", "stylesheet": "style.css",
                         "fragment": "fragment.html"}
        (self.home / "style.css").write_text(".glow{color:var(--crs-accent)}")
        (self.home / "fragment.html").write_text('<div class="glow">Test &amp; light</div>')
        self.save_manifest()

    def save_manifest(self):
        (self.home / "manifest.json").write_text(json.dumps(self.manifest))

    def test_markup_is_rebuilt_and_escaped(self):
        (self.home / "fragment.html").write_text('<div title="&quot;&gt;&lt;script&gt;">&lt;img&gt;</div>')
        result = json.loads(package_snapshot(self.home, self.manifest))
        self.assertNotIn("<script>", result["fragment"])
        self.assertIn("&lt;img&gt;", result["fragment"])

    def test_navigation_and_active_markup_rejected(self):
        for markup in ['<a href="https://example.invalid">link</a>', '<meta http-equiv="refresh">',
                       '<iframe src="/api/state"></iframe>', '<form></form>', '<svg></svg>',
                       '<script></script>', '<img onerror="x()" src="x.png">', '<div><span></div>',
                       '<div class="x" class="y"></div>', '<!doctype html>']:
            with self.subTest(markup=markup):
                (self.home / "fragment.html").write_text(markup)
                with self.assertRaises(ValueError):
                    package_snapshot(self.home, self.manifest)

    def test_images_cannot_escape_or_use_other_routes(self):
        for src in ["../other.png", "/api/state", "https://example.invalid/x.png", "%2e%2e/x.png",
                    "x.svg", "data:image/png,abc", "missing.png"]:
            with self.subTest(src=src):
                (self.home / "fragment.html").write_text(f'<img src="{src}">')
                with self.assertRaises(ValueError):
                    package_snapshot(self.home, self.manifest)

    def test_declared_scripts_and_native_claims_rejected(self):
        for field, value in [("script", "page.js"), ("worker_script", "worker.js"),
                             ("native_renderer", True)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                package_snapshot(self.home, self.manifest | {field: value})

    def test_symlink_and_route_traversal_rejected(self):
        outside = self.root / "outside.css"
        outside.write_text("private")
        (self.home / "escape.css").symlink_to(outside)
        with self.assertRaises(ValueError):
            package_snapshot(self.home, self.manifest)
        for url in ["/component-html/installed/backgrounds/../test.html-css", "/component-html/guest/cards/test.html-css",
                    "https://example.invalid/component-html/installed/backgrounds/test.html-css"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                resolve_html({"installed": self.root}, url)

    def test_private_origin_snapshots_resources_and_denies_other_routes(self):
        runtime = ComponentWorkers(lambda: {"installed": self.root},
                                   Path(__file__).resolve().parents[1] / "templates/component_html",
                                   resolver=resolve_html, origin_factory=HTMLOrigin)
        self.addCleanup(runtime.close)
        result = runtime.acquire("/component-html/installed/backgrounds/test.html-css", "1" * 32,
                                 "http://127.0.0.1:8765", 8765)
        origin = result["origin"]
        (self.home / "style.css").write_text("changed after origin creation")
        with urllib.request.urlopen(origin + "/package/style.css") as response:
            self.assertIn(b".glow", response.read())
            policy = response.headers["Content-Security-Policy"]
            for rule in ["connect-src 'none'", "worker-src 'none'", "object-src 'none'",
                         "base-uri 'none'", "form-action 'none'", "frame-src 'none'"]:
                self.assertIn(rule, policy)
            self.assertIn(f"script-src {origin}/bootstrap.js;", policy)
            self.assertNotIn("unsafe-eval", policy)
        for path in ["/api/state", "/manifest.json", "/package/fragment.html", "/package/page.js",
                     "/package/../outside.css", "/component-assets/installed/other.png"]:
            with self.subTest(path=path), self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(origin + path)
            self.assertEqual(caught.exception.code, 404)
            caught.exception.close()
        runtime.release("1" * 32)
        self.assertFalse(runtime.sessions)

    def test_opt_in_metadata_routes_without_host_assets(self):
        component = TemplateManager._validate_manifest(self.manifest, self.home)
        self.assertEqual(component["render_mode"], "html_css")
        manager = TemplateManager(self.root, self.root / "bundled")
        urls = manager.component_urls("background", "test.html-css")
        self.assertEqual(urls["script_url"], "/component-html/installed/backgrounds/test.html-css")
        self.assertEqual(urls["stylesheet_url"], "")
        self.assertEqual(urls["fragment_url"], "")


if __name__ == "__main__":
    unittest.main()
