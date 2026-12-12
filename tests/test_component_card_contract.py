"""Confined Card installation, immutable origins, and package-only boundaries."""
import json
from pathlib import Path
import tempfile
import unittest
import urllib.error
import urllib.request

from chi_rho_studio.component_html import HTMLOrigin, package_snapshot, resolve_html
from chi_rho_studio.component_worker import ComponentWorkers
from chi_rho_studio.template_manager import TemplateManager


class ConfinedCardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / 'cards/test.confined-card'; self.home.mkdir(parents=True)
        self.manifest = {'format_version': 1, 'package_type': 'card', 'render_mode': 'html_css',
                         'id': 'test.confined-card', 'name': 'Confined Card', 'version': '1.0.0',
                         'stylesheet': 'style.css', 'fragment': 'fragment.html',
                         'capabilities': {'blur': True, 'frost': True},
                         'visual_defaults': {'blur': 50, 'frost': 50}}
        (self.home / 'style.css').write_text('#cardDecorationHost { border: 3px solid var(--crs-card-border); }')
        (self.home / 'fragment.html').write_text('<div class="rim"></div>')
        self.save()

    def save(self):
        (self.home / 'manifest.json').write_text(json.dumps(self.manifest))

    def runtime(self):
        runtime = ComponentWorkers(lambda: {'installed': self.root},
            Path(__file__).resolve().parents[1] / 'templates/component_html',
            resolver=resolve_html, origin_factory=HTMLOrigin)
        self.addCleanup(runtime.close)
        return runtime

    def test_installer_routes_only_to_isolated_card_origin(self):
        component = TemplateManager._validate_manifest(self.manifest, self.home)
        self.assertEqual(component['capabilities']['blur'], True)
        manager = TemplateManager(self.root, self.root / 'bundled')
        urls = manager.component_urls('card', self.manifest['id'])
        self.assertEqual(urls['script_url'], '/component-html/installed/cards/test.confined-card')
        self.assertEqual(urls['stylesheet_url'], '')
        self.assertEqual(urls['fragment_url'], '')

    def test_origin_exposes_decoration_and_safe_blur_flag_without_host_text(self):
        result = self.runtime().acquire('/component-html/installed/cards/test.confined-card',
                                       '2' * 32, 'http://127.0.0.1:8765', 8765)
        self.assertEqual(result['effects'], {'blur': True})
        with urllib.request.urlopen(result['url']) as response:
            document = response.read().decode()
            self.assertIn('id="cardDecorationHost"', document)
            self.assertIn('data-card-id="test.confined-card"', document)
            self.assertNotIn('scripture-content', document)
            self.assertNotIn('content-window', document)
            self.assertIn("connect-src 'none'", response.headers['Content-Security-Policy'])
        (self.home / 'style.css').write_text('CHANGED AFTER ACQUISITION')
        with urllib.request.urlopen(result['origin'] + '/package/style.css') as response:
            self.assertNotIn(b'CHANGED', response.read())
        for route in ('/api/state', '/api/component-worker-release', '/manifest.json', '/package/fragment.html', '/package/../private.txt'):
            with self.subTest(route=route), self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(result['origin'] + route)
            self.assertEqual(error.exception.code, 404); error.exception.close()

    def test_card_and_background_leases_are_independent(self):
        background = self.root / 'backgrounds/test.confined-background'; background.mkdir(parents=True)
        manifest = self.manifest | {'package_type': 'background', 'id': 'test.confined-background'}
        for name in ('style.css', 'fragment.html'):
            (background / name).write_bytes((self.home / name).read_bytes())
        (background / 'manifest.json').write_text(json.dumps(manifest))
        runtime = self.runtime()
        card = runtime.acquire('/component-html/installed/cards/test.confined-card', '3' * 32, 'http://127.0.0.1:8765', 8765)
        bg = runtime.acquire('/component-html/installed/backgrounds/test.confined-background', '4' * 32, 'http://127.0.0.1:8765', 8765)
        self.assertNotEqual(card['origin'], bg['origin'])
        self.assertEqual(bg['effects'], {'blur': False})
        runtime.release('3' * 32)
        self.assertEqual(len(runtime.sessions), 1)
        with urllib.request.urlopen(bg['url']) as response:
            self.assertIn(b'backgroundHost', response.read())

    def test_script_navigation_and_external_resource_installation_rejected(self):
        for field, value in (('script', 'page.js'), ('worker_script', 'page.js'), ('native_renderer', True)):
            (self.home / 'page.js').write_text('fetch("/api/state")')
            with self.subTest(field=field), self.assertRaises(ValueError):
                package_snapshot(self.home, self.manifest | {field: value})
        for markup in ('<script></script>', '<iframe></iframe>', '<a href="/api/state">go</a>', '<div onclick="x()"></div>'):
            (self.home / 'fragment.html').write_text(markup)
            with self.subTest(markup=markup), self.assertRaises(ValueError):
                package_snapshot(self.home, self.manifest)
        (self.home / 'fragment.html').write_text('<div></div>')
        for css in ('@import "https://example.invalid/style.css";', '.rim {background:url(../../private.png)}', '.rim {background:url(/api/state)}'):
            (self.home / 'style.css').write_text(css)
            with self.subTest(css=css), self.assertRaises(ValueError):
                TemplateManager._validate_manifest(self.manifest, self.home)

    def test_route_identity_and_symlinks_rejected(self):
        self.manifest['package_type'] = 'background'; self.save()
        with self.assertRaises(ValueError): resolve_html({'installed': self.root}, '/component-html/installed/cards/test.confined-card')
        self.manifest['package_type'] = 'card'; self.manifest['id'] = 'test.other'; self.save()
        with self.assertRaises(ValueError): resolve_html({'installed': self.root}, '/component-html/installed/cards/test.confined-card')
        self.manifest['id'] = 'test.confined-card'; self.save()
        outside = self.root / 'private.css'; outside.write_text('PRIVATE')
        (self.home / 'escape.css').symlink_to(outside)
        with self.assertRaises(ValueError): package_snapshot(self.home, self.manifest)


if __name__ == '__main__': unittest.main()
