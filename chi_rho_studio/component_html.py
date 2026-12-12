"""Opt-in decorative HTML/CSS backgrounds with immutable package-only assets.

Package JavaScript and navigation markup are intentionally unsupported. Trusted
bootstrap code receives drawing controls only, never Scripture or host layout.
"""
from __future__ import annotations

import base64
import html
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
from urllib.parse import unquote, urlsplit

from .component_worker import ID_RE

MIMES = {".css": "text/css; charset=utf-8", ".png": "image/png",
         ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
         ".gif": "image/gif", ".woff": "font/woff", ".woff2": "font/woff2"}
IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def local_path(value: str) -> Path:
    parsed = urlsplit(value)
    path = unquote(parsed.path)
    relative = Path(path)
    if (not path or parsed.scheme or parsed.netloc or parsed.query or parsed.fragment
            or relative.is_absolute() or ".." in relative.parts
            or "\\" in path or ":" in path or "%" in path):
        raise ValueError("HTML/CSS assets must use package-relative file paths.")
    return relative


class DecorationParser(HTMLParser):
    """Reconstruct a small decorative vocabulary rather than injecting raw HTML."""
    TAGS = {"div", "span", "section", "p", "img", "br"}
    VOID = {"img", "br"}
    ATTRS = {"id", "class", "style", "title", "aria-label", "aria-hidden"}

    def __init__(self, image_base: Path):
        super().__init__(convert_charrefs=True)
        self.image_base = image_base
        self.output = []
        self.stack = []
        self.images = set()

    def handle_starttag(self, tag, attrs):
        if tag not in self.TAGS:
            raise ValueError(f"Unsupported decorative HTML element: {tag}")
        rendered = []
        seen = set()
        for key, value in attrs:
            if key in seen:
                raise ValueError("Duplicate decorative HTML attribute.")
            seen.add(key)
            if key not in self.ATTRS and not (tag == "img" and key in {"src", "alt"}):
                raise ValueError(f"Unsupported decorative HTML attribute: {key}")
            value = value or ""
            if key == "src":
                relative = self.image_base / local_path(value)
                if relative.suffix.lower() not in IMAGES:
                    raise ValueError("Decorative HTML images must use packaged raster images.")
                self.images.add(relative.as_posix())
                value = "/package/" + relative.as_posix()
            rendered.append(f' {key}="{html.escape(value, quote=True)}"')
        self.output.append("<" + tag + "".join(rendered) + ">")
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            raise ValueError("Decorative HTML must use balanced elements.")
        self.output.append("</" + tag + ">")

    def handle_data(self, data):
        self.output.append(html.escape(data))

    def handle_decl(self, decl):
        raise ValueError("Decorative HTML must be a fragment, without document declarations.")

    def unknown_decl(self, decl):
        raise ValueError("Unsupported decorative HTML declaration.")


def package_snapshot(home: Path, manifest: dict) -> bytes:
    home = home.resolve()
    if (manifest.get("package_type") not in {"background", "card"} or manifest.get("render_mode") != "html_css"
            or manifest.get("script") or manifest.get("worker_script") or manifest.get("native_renderer")):
        raise ValueError("HTML/CSS mode supports script-free Background and Card packages only.")

    def read(relative: Path):
        target = home / relative
        resolved = target.resolve()
        if (not resolved.is_relative_to(home) or not resolved.is_file()
                or any(parent.is_symlink() for parent in [target, *target.parents] if parent != home)):
            raise ValueError("HTML/CSS package asset is missing or uses a symlink.")
        if resolved.stat().st_size > 4 * 1024 * 1024:
            raise ValueError("HTML/CSS package assets may not exceed 4 MiB each.")
        return resolved.read_bytes()

    css = local_path(str(manifest.get("stylesheet", "style.css")))
    if css.suffix.lower() != ".css":
        raise ValueError("HTML/CSS decorations need a CSS stylesheet.")
    read(css).decode("utf-8")
    fragment = str(manifest.get("fragment", ""))
    parser = DecorationParser(local_path(fragment).parent if fragment else Path())
    if fragment:
        if local_path(fragment).suffix.lower() not in {".html", ".htm"}:
            raise ValueError("Invalid HTML/CSS fragment file.")
        parser.feed(read(local_path(fragment)).decode("utf-8"))
        parser.close()
        if parser.stack:
            raise ValueError("Decorative HTML must use balanced elements.")
    assets = {}
    total = 0
    for target in sorted(home.rglob("*")):
        if target.is_symlink():
            raise ValueError("HTML/CSS package symlinks are unsupported.")
        if target.is_file() and target.suffix.lower() in MIMES:
            relative = target.relative_to(home)
            local_path(relative.as_posix())
            body = read(relative)
            total += len(body)
            if total > 16 * 1024 * 1024:
                raise ValueError("HTML/CSS runtime assets may not exceed 16 MiB per package.")
            assets[relative.as_posix()] = base64.b64encode(body).decode("ascii")
    if not parser.images.issubset(assets):
        raise ValueError("Decorative HTML references a missing packaged image.")
    return json.dumps({"stylesheet": css.as_posix(), "fragment": "".join(parser.output),
                       "kind": manifest["package_type"], "id": str(manifest.get("id", "")),
                       "effects": {"blur": manifest["package_type"] == "card" and isinstance(manifest.get("capabilities"), dict) and manifest["capabilities"].get("blur") is True},
                       "assets": assets}, sort_keys=True).encode("utf-8")


def resolve_html(roots: dict, url: str) -> tuple[Path, bytes]:
    parsed = urlsplit(url)
    parts = parsed.path.split("/")
    if (parsed.scheme or parsed.netloc or parsed.query or parsed.fragment or len(parts) != 5
            or parts[:2] != ["", "component-html"]
            or parts[2] not in {"installed", "bundled", "guest"}
            or parts[3] not in {"backgrounds", "cards"} or not ID_RE.fullmatch(parts[4])):
        raise ValueError("Invalid HTML/CSS background URL.")
    configured = roots.get(parts[2])
    if configured is None:
        raise ValueError("Component root unavailable.")
    root = Path(configured).resolve()
    home = root / parts[3] / parts[4]
    if home.is_symlink() or not home.resolve().is_relative_to(root):
        raise ValueError("HTML/CSS package escapes its component root.")
    manifest_path = home / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.resolve().is_relative_to(home.resolve()):
        raise ValueError("HTML/CSS manifest escapes its package.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if str(manifest.get("package_type", "")) + "s" != parts[3] or manifest.get("id") != parts[4]:
        raise ValueError("HTML/CSS route does not match the package identity.")
    return home, package_snapshot(home, manifest)


class HTMLOrigin:
    def __init__(self, snapshot: bytes, host_origin: str, assets: Path):
        self.leases = set()
        self.last_used = time.monotonic()
        data = json.loads(snapshot)
        package_assets = {key: base64.b64decode(value) for key, value in data["assets"].items()}
        owner = self
        kind = data.get("kind", "background")
        self.effects = {"blur": kind == "card" and data.get("effects", {}).get("blur") is True}
        decoration_id = "cardDecorationHost" if kind == "card" else "backgroundHost"
        stage_attribute = "data-card-id" if kind == "card" else "data-background-id"
        document = ('<!doctype html><meta charset="utf-8">'
                    '<style>html,body{margin:0;width:100%;height:100%;overflow:hidden;background:transparent}'
                    '#stage,#backgroundHost,#cardDecorationHost{position:absolute;inset:0}*{box-sizing:border-box}</style>'
                    '<link rel="stylesheet" href="/package/' + html.escape(data["stylesheet"], quote=True) + '">'
                    '<div id="stage" ' + stage_attribute + '="' + html.escape(data.get("id", ""), quote=True) + '"><div id="' + decoration_id + '" class="crs-' + kind + '">' + data["fragment"] + '</div></div>'
                    '<script src="/bootstrap.js"></script>').encode("utf-8")
        bootstrap = (assets / "bootstrap.js").read_text(encoding="utf-8").replace(
            "__CRS_HOST_ORIGIN__", json.dumps(host_origin)).encode("utf-8")

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                path = unquote(urlsplit(self.path).path)
                if path == "/":
                    body, mime = document, "text/html; charset=utf-8"
                elif path == "/bootstrap.js":
                    body, mime = bootstrap, "text/javascript; charset=utf-8"
                elif path.startswith("/package/") and path[9:] in package_assets:
                    key = path[9:]
                    body, mime = package_assets[key], MIMES[Path(key).suffix.lower()]
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                for name, value in {"Content-Type": mime, "Content-Length": str(len(body)),
                                    "Cache-Control": "no-store", "Content-Security-Policy": owner.policy,
                                    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                                    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), autoplay=()"}.items():
                    self.send_header(name, value)
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_POST(self):
                self.send_error(403)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.origin = f"http://127.0.0.1:{self.httpd.server_port}"
        self.policy = (f"default-src 'none'; script-src {self.origin}/bootstrap.js; "
                       f"style-src 'unsafe-inline' {self.origin}/package/; "
                       f"img-src {self.origin}/package/; font-src {self.origin}/package/; "
                       f"connect-src 'none'; worker-src 'none'; object-src 'none'; base-uri 'none'; "
                       f"form-action 'none'; frame-src 'none'; frame-ancestors {host_origin}")
        self.thread = threading.Thread(target=lambda: self.httpd.serve_forever(poll_interval=.1),
                                       name="crs-html-css-origin", daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=1)
