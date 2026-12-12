"""Experimental canvas-worker backgrounds; no Media transport or audio handling."""
from __future__ import annotations

import hashlib
import json
import math
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlsplit

CLIENT_RE = re.compile(r"^[a-f0-9]{32}$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
WORKER_CSP = "default-src 'none'; connect-src 'none'; script-src 'none'; worker-src 'none'; object-src 'none'"


def resolve_worker(roots: dict, url: str) -> tuple[Path, bytes]:
    parsed = urlsplit(url)
    if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment:
        raise ValueError("Worker must use a local component URL.")
    parts = parsed.path.split("/")
    if (len(parts) < 6 or parts[:2] != ["", "component-worker"]
            or parts[2] not in {"installed", "bundled", "guest"}
            or parts[3] != "backgrounds" or not ID_RE.fullmatch(parts[4])):
        raise ValueError("Invalid worker background URL.")
    configured = roots.get(parts[2])
    if configured is None:
        raise ValueError("Component root unavailable.")
    root = Path(configured).resolve()
    home = (root / "backgrounds" / parts[4]).resolve()
    if not home.is_relative_to(root):
        raise ValueError("Worker package escapes component root.")
    manifest = json.loads((home / "manifest.json").read_text(encoding="utf-8"))
    relative = Path("/".join(parts[5:]))
    declared = str(manifest.get("worker_script", ""))
    if (manifest.get("package_type") != "background"
            or relative.is_absolute() or ".." in relative.parts
            or "\\" in str(relative) or ":" in str(relative)
            or str(relative) != declared or relative.suffix.lower() != ".js"
            or manifest.get("script") or manifest.get("fragment")):
        raise ValueError("Only the declared background worker is available.")
    target = (home / relative).resolve()
    if not target.is_relative_to(home) or not target.is_file():
        raise ValueError("Worker escapes its package or is missing.")
    if target.stat().st_size > 1024 * 1024:
        raise ValueError("Experimental worker scripts may not exceed 1 MiB.")
    script = target.read_bytes()
    script.decode("utf-8")
    return home, script


class WorkerOrigin:
    def __init__(self, script: bytes, host_origin: str, assets: Path):
        self.leases = set()
        self.last_used = time.monotonic()
        self.host_origin = host_origin
        self.script = script
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                path = urlsplit(self.path).path
                if path == "/worker.js":
                    body, mime, policy = owner.script, "text/javascript; charset=utf-8", WORKER_CSP
                elif path == "/":
                    body = (assets / "index.html").read_bytes()
                    mime, policy = "text/html; charset=utf-8", owner.page_policy
                elif path == "/bootstrap.js":
                    body = (assets / "bootstrap.js").read_text(encoding="utf-8").replace(
                        "__CRS_HOST_ORIGIN__", json.dumps(host_origin)).encode("utf-8")
                    mime, policy = "text/javascript; charset=utf-8", owner.page_policy
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Security-Policy", policy)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), autoplay=()")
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
        self.page_policy = (
            f"default-src 'none'; script-src {self.origin}/bootstrap.js; "
            f"worker-src {self.origin}/worker.js; style-src 'unsafe-inline'; "
            f"connect-src 'none'; object-src 'none'; base-uri 'none'; "
            f"form-action 'none'; frame-ancestors {host_origin}")
        self.thread = threading.Thread(target=lambda: self.httpd.serve_forever(poll_interval=.1),
                                       name="crs-component-worker-origin", daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=1)


class ComponentWorkers:
    def __init__(self, roots, assets: Path, *, ttl=15, clock=time.monotonic,
                 resolver=resolve_worker, origin_factory=WorkerOrigin):
        self.resolver = resolver
        self.origin_factory = origin_factory
        self.roots = roots
        self.assets = Path(assets)
        self.ttl = ttl
        self.clock = clock
        self.sessions = {}
        self.clients = {}
        self.timelines = {}
        self.lock = threading.RLock()
        self.stopping = threading.Event()
        self.reaper = threading.Thread(target=self._reap, name="crs-worker-cleanup", daemon=True)
        self.reaper.start()

    def acquire(self, url: str, client: str, host_origin: str, host_port: int,
                *, channel="output", motion=None) -> dict:
        if not CLIENT_RE.fullmatch(client):
            raise ValueError("Invalid worker client.")
        parsed = urlsplit(host_origin)
        if (parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1"}
                or parsed.port != host_port or parsed.path or parsed.query
                or parsed.fragment or parsed.username or parsed.password):
            raise ValueError("Experimental worker backgrounds require local CRS/OBS playback.")
        home, script = self.resolver(self.roots(), url)
        key = (str(home), hashlib.sha256(script).hexdigest(), host_origin)
        if channel not in {"output", "presentation"} and not re.fullmatch(r"settings-[a-f0-9]{32}", channel):
            raise ValueError("Invalid drawing timeline channel.")
        if motion is not None and not isinstance(motion, dict):
            raise ValueError("Invalid drawing motion settings.")
        with self.lock:
            if self.stopping.is_set():
                raise ValueError("Worker runtime stopped.")
            old_key = self.clients.get(client, (None, 0))[0]
            if old_key is not None and old_key != key:
                self._release(client)
            if key not in self.sessions:
                if len(self.sessions) >= 12:
                    raise ValueError("Too many worker package origins.")
                self.sessions[key] = self.origin_factory(script, host_origin, self.assets)
            session = self.sessions[key]
            session.leases.add(client)
            session.last_used = self.clock()
            self.clients[client] = (key, self.clock())
            timeline = self._timeline(key[:2] + (channel,), motion or {})
            return {"url": session.origin + "/", "origin": session.origin, "timeline": timeline, "effects": getattr(session, "effects", {})}

    def _timeline(self, key, motion):
        """An app-owned playhead survives output layer swaps and hidden workers."""
        now = self.clock()
        if key not in self.timelines:
            if len(self.timelines) >= 64:
                oldest = min(self.timelines, key=lambda item: self.timelines[item]["at"])
                self.timelines.pop(oldest)
            self.timelines[key] = {"at": now, "phase": 0., "spin": 0.,
                                   "phase_rate": 0., "spin_rate": 0., "css_time_ms": 0., "css_rate": 0.}
        timeline = self.timelines[key]
        elapsed = max(0., now - timeline["at"])
        timeline["phase"] = (timeline["phase"] + elapsed * timeline["phase_rate"]) % 1
        timeline["spin"] = (timeline["spin"] + elapsed * timeline["spin_rate"]) % (2 * math.pi)
        timeline["css_time_ms"] += elapsed * 1000 * timeline["css_rate"]
        timeline["at"] = now

        def bounded(name, default, low, high):
            try:
                value = float(motion.get(name, default))
                return min(high, max(low, value)) if math.isfinite(value) else default
            except (ValueError, TypeError):
                return default

        speed = bounded("speed", 15., 1., 100.)
        rotation = bounded("rotation", 0., 0., 1.)
        gentle = motion.get("gentle") is True
        moving = motion.get("animate", True) is True
        duration = (61 - speed * .5) * (2.8 if gentle else 1)
        timeline["phase_rate"] = 1 / (duration * 4) if moving else 0.
        timeline["spin_rate"] = rotation * .045 * (.45 if gentle else 1) if moving else 0.
        timeline["css_rate"] = 48 / duration if moving else 0.
        return {name: timeline[name] for name in ("phase", "spin", "phase_rate", "spin_rate", "css_time_ms", "css_rate")} | {
            "timestamp_ms": time.time() * 1000}

    def _release(self, client):
        entry = self.clients.pop(client, None)
        if entry is not None:
            session = self.sessions.get(entry[0])
            if session:
                session.leases.discard(client)
                if not session.leases:
                    self.sessions.pop(entry[0]).close()

    def release(self, client):
        with self.lock:
            self._release(client)

    def sweep(self):
        with self.lock:
            now = self.clock()
            for client, (_key, used) in list(self.clients.items()):
                if now - used > self.ttl:
                    self._release(client)

    def _reap(self):
        while not self.stopping.wait(2):
            self.sweep()

    def close(self):
        self.stopping.set()
        self.reaper.join(timeout=3)
        with self.lock:
            for session in self.sessions.values():
                session.close()
            self.sessions.clear()
            self.clients.clear()
            self.timelines.clear()
