from __future__ import annotations

import copy
import errno
import json
import mimetypes
import math
import mmap
import re
import secrets
import struct
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from PySide6.QtCore import QByteArray, QBuffer, QIODevice
from PySide6.QtGui import QImage

from .html_scene_capture import CAPTURE_TIMEOUT, MAX_CAPTURE_BYTES, validate_capture_values
from .scene_duration import normalize_duration_feedback
from . import __version__
from .state import OutputState
from .component_worker import ComponentWorkers
from .component_html import HTMLOrigin, resolve_html


class SceneHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address,
        handler,
        root: Path,
        user_assets_root: Path,
        installed_components_root: Path,
        bundled_components_root: Path,
        state: OutputState,
    ):
        super().__init__(address, handler)
        self.root = Path(root).resolve()
        self.user_assets_root = Path(user_assets_root).resolve()
        self.installed_components_root = Path(installed_components_root).resolve()
        self.bundled_components_root = Path(bundled_components_root).resolve()
        self.guest_components_root: Path | None = None
        self.user_assets_root.mkdir(parents=True, exist_ok=True)
        self.installed_components_root.mkdir(parents=True, exist_ok=True)
        self.state = state
        self.settings_preview_states: dict[str, dict] = {}
        self.settings_preview_ready_revisions: dict[str, int] = {}
        self.settings_preview_card_size_feedbacks: dict[str, dict] = {}
        self.settings_preview_typography_feedbacks: dict[str, dict] = {}
        self.settings_preview_duration_feedbacks: dict[str, dict] = {}
        self.settings_preview_capture_requests: dict[str, dict] = {}
        self.settings_preview_lock = threading.RLock()
        # Local Preview/Presentation standard CEF renderers publish the latest
        # content revision that has reached a browser paint.  Mixed-content
        # handoffs use this readiness marker instead of uncovering the new page
        # on a timer while its CEF pixels may still belong to the old state.
        self.local_render_ready_lock = threading.RLock()
        self.local_render_ready_revisions: dict[str, int] = {
            "preview": -1,
            "presentation": -1,
        }
        # Custom HTML is executed canonically by the app-owned CEF session.
        # OBS/browser output may mirror those exact pixels instead of running a
        # second visual copy of arbitrary user HTML.  The framebuffer itself
        # stays in the CEF mmap file; this server only holds its current path
        # and a small encoded-frame cache for the browser source.
        self.custom_html_lock = threading.RLock()
        self.custom_html_source = ""
        self.custom_html_audio_state = None
        self.custom_html_frame_path: Path | None = None
        self.custom_html_ready = False
        self.custom_html_cache_path: Path | None = None
        self.custom_html_cache_sequence = 0
        self.custom_html_cache_content_type = ""
        self.custom_html_cache_bytes = b""

        self.component_workers = ComponentWorkers(
            lambda: {"installed": self.installed_components_root,
                     "bundled": self.bundled_components_root,
                     "guest": self.guest_components_root},
            self.root.parent / "component_worker",
        )

        self.component_html = ComponentWorkers(
            lambda: {"installed": self.installed_components_root,
                     "bundled": self.bundled_components_root,
                     "guest": self.guest_components_root},
            self.root.parent / "component_html",
            resolver=resolve_html, origin_factory=HTMLOrigin,
        )

    def server_close(self):
        workers = getattr(self, "component_workers", None)
        if workers is not None:
            workers.close()
        html_runtime = getattr(self, "component_html", None)
        if html_runtime is not None:
            html_runtime.close()
        super().server_close()


class SceneRequestHandler(BaseHTTPRequestHandler):
    server_version = f"ChiRhoStudio/{__version__}"

    def log_message(self, format, *args):
        return

    def _json(self, payload: dict, status=HTTPStatus.OK):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8"))

    def _serve_file(self, root: Path, relative: Path) -> None:
        if relative.is_absolute() or ".." in relative.parts:
            self.send_error(HTTPStatus.BAD_REQUEST)
            return
        target = (root / relative).resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        file_size = target.stat().st_size
        start = 0
        end = file_size - 1
        status = HTTPStatus.OK

        if file_size == 0:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        # Chromium commonly requests byte ranges for local video playback and
        # seeking. Supporting a single range keeps announcement videos reliable
        # without loading the entire file into memory.
        range_header = str(self.headers.get("Range", "")).strip()
        if range_header:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header)
            if not match:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.end_headers()
                return
            start_text, end_text = match.groups()
            try:
                if start_text:
                    start = int(start_text)
                    end = int(end_text) if end_text else file_size - 1
                elif end_text:
                    suffix_length = int(end_text)
                    if suffix_length <= 0:
                        raise ValueError
                    start = max(0, file_size - suffix_length)
                    end = file_size - 1
                else:
                    raise ValueError
            except ValueError:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.end_headers()
                return
            if start < 0 or start >= file_size or end < start:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.end_headers()
                return
            end = min(end, file_size - 1)
            status = HTTPStatus.PARTIAL_CONTENT

        content_length = max(0, end - start + 1)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(content_length))
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command == "HEAD" or content_length == 0:
            return
        with target.open("rb") as handle:
            handle.seek(start)
            remaining = content_length
            while remaining > 0:
                chunk = handle.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    # Chromium may cancel an old range request while probing,
                    # seeking, reloading, or replacing an announcement video.
                    self.close_connection = True
                    return
                remaining -= len(chunk)

    def _serve_local_prepared_asset(self, relative: Path) -> None:
        """Serve local Preview/Presentation HTML with a tiny lifecycle gate.

        The route mirrors /user-assets so relative resources keep working. HTML
        receives an early CSS-animation pause + activate/deactivate message
        listener; every other asset is served byte-for-byte unchanged.
        """
        if relative.is_absolute() or ".." in relative.parts:
            self.send_error(HTTPStatus.BAD_REQUEST)
            return
        root = self.server.user_assets_root.resolve()
        target = (root / relative).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if target.suffix.casefold() not in {".html", ".htm"}:
            self._serve_file(root, relative)
            return

        try:
            html = target.read_text(encoding="utf-8-sig")
        except (UnicodeDecodeError, OSError):
            # Unknown/legacy encoding: preserve the established raw serving path
            # rather than corrupting imported Custom HTML.
            self._serve_file(root, relative)
            return

        lifecycle = (
            '<style id="chiRhoPrepareGate">\n'
            'html.chirho-preparing *,\n'
            'html.chirho-preparing *::before,\n'
            'html.chirho-preparing *::after {\n'
            '  animation-play-state: paused !important;\n'
            '}\n'
            '</style>\n'
            '<script>\n'
            '(() => {\n'
            '  const root = document.documentElement;\n'
            '  root.classList.add("chirho-preparing");\n'
            '  const setPrepared = prepared => {\n'
            '    root.classList.toggle("chirho-preparing", Boolean(prepared));\n'
            '    window.dispatchEvent(new CustomEvent(prepared ? "chirho:deactivate" : "chirho:activate"));\n'
            '  };\n'
            '  window.addEventListener("message", event => {\n'
            '    const data = event.data;\n'
            '    const type = typeof data === "string" ? data : (data && data.type);\n'
            '    if (type === "chi-rho-html-activate") setPrepared(false);\n'
            '    if (type === "chi-rho-html-deactivate") setPrepared(true);\n'
            '  });\n'
            '})();\n'
            '</script>\n'
        )
        match = re.search(r"<head\b[^>]*>", html, flags=re.IGNORECASE)
        if match:
            html = html[: match.end()] + lifecycle + html[match.end() :]
        else:
            html = lifecycle + html
        body = html.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def _serve_obs_audio_asset(self, relative: Path) -> None:
        """Inject trusted audio policy code inside the still-opaque OBS iframe."""
        if relative.is_absolute() or ".." in relative.parts:
            self.send_error(HTTPStatus.BAD_REQUEST)
            return
        root = self.server.user_assets_root.resolve()
        target = (root / relative).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if target.suffix.casefold() not in {".html", ".htm"}:
            self._serve_file(root, relative)
            return
        try:
            html = target.read_text(encoding="utf-8-sig")
        except (UnicodeDecodeError, OSError):
            self.send_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "OBS HTML audio requires UTF-8 HTML")
            return
        bridge = '<script src="/api/obs-html-audio-bridge.js"></script>\n'
        match = re.search(r"<head\b[^>]*>", html, flags=re.IGNORECASE)
        if match:
            html = html[:match.end()] + bridge + html[match.end():]
        else:
            html = bridge + html
        body = html.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                self.close_connection = True

    def _serve_custom_html_audio_state(self) -> None:
        state = self.server.state.snapshot()
        with self.server.custom_html_lock:
            sample = self.server.custom_html_audio_state
            available = (sample is not None and self.server.custom_html_ready
                and sample["source"] == self.server.custom_html_source
                and sample["source"] == str(state.get("html_url") or state.get("media_url") or "")
                and sample["revision"] == state.get("content_revision")
                and time.monotonic() - sample["received_at"] < 1)
            payload = ({key: value for key, value in sample.items() if key != "received_at"}
                       if available else {})
        self._json({"available": bool(available), "server_time": time.time(), **payload})

    def _serve_custom_html_frame(self, query: dict[str, list[str]]) -> None:
        """Serve the latest canonical CEF Custom-HTML frame to OBS output.

        The app-owned CEF helper writes a stable BGRA framebuffer into mmap.
        We read a coherent sequence and encode it with Qt's native image
        codecs. WebP preserves alpha and is normally much smaller than raw
        1280x720 BGRA; PNG is the compatibility fallback.  Encoded bytes are
        cached per CEF sequence so the two OBS transition layers never encode
        the same frame twice.
        """

        requested_source = str((query.get("source") or [""])[0]).strip()
        try:
            after_sequence = int(str((query.get("after") or ["0"])[0]) or "0")
        except ValueError:
            after_sequence = 0
        raw_bgra = str((query.get("format") or [""])[0]).strip().casefold() in {"bgra", "raw"}

        with self.server.custom_html_lock:
            source = self.server.custom_html_source
            frame_path = self.server.custom_html_frame_path
            ready = self.server.custom_html_ready
            cached_path = self.server.custom_html_cache_path
            cached_sequence = self.server.custom_html_cache_sequence
            cached_type = self.server.custom_html_cache_content_type
            cached_bytes = self.server.custom_html_cache_bytes

        if (
            not ready
            or not source
            or frame_path is None
            or (requested_source and requested_source != source)
        ):
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        # A second transition layer may request the sequence we just encoded.
        # Raw BGRA deliberately bypasses this encoded-image cache: there is no
        # codec work to amortize, and each consumer must receive the newest
        # coherent framebuffer bytes directly.
        if (
            not raw_bgra
            and cached_path == frame_path
            and cached_sequence > after_sequence
            and cached_bytes
        ):
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", cached_type or "image/webp")
            self.send_header("Content-Length", str(len(cached_bytes)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-CRS-Sequence", str(cached_sequence))
            self.end_headers()
            if self.command != "HEAD":
                try:
                    self.wfile.write(cached_bytes)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    self.close_connection = True
            return

        try:
            with frame_path.open("rb", buffering=0) as handle:
                with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                    if len(mm) < 64:
                        raise ValueError("short framebuffer")
                    header = struct.unpack("<6I2Q24s", mm[:64])
                    magic, version, width, height, stride, pixel_format, seq1, _paint_ns, _ = header
                    if (
                        magic != 0x46535243
                        or version != 2
                        or pixel_format != 1
                        or width <= 0
                        or height <= 0
                        or seq1 == 0
                        or (seq1 & 1)
                    ):
                        raise ValueError("framebuffer not ready")
                    if seq1 <= after_sequence:
                        self.send_response(HTTPStatus.NO_CONTENT)
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("X-CRS-Sequence", str(seq1))
                        self.end_headers()
                        return
                    end = 64 + stride * height
                    if end > len(mm):
                        raise ValueError("short framebuffer payload")
                    frame = bytes(mm[64:end])
                    seq2 = struct.unpack("<6I2Q24s", mm[:64])[6]
                    if seq2 != seq1 or (seq2 & 1):
                        raise ValueError("frame changed while reading")
        except (OSError, ValueError):
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        if raw_bgra:
            # OBS/browser output can upload the CEF framebuffer straight into
            # a WebGL texture. This removes the per-frame WebP encode/decode
            # cycle while preserving premultiplied alpha and the exact CEF
            # pixels. The sequence guard above guarantees this byte copy is a
            # coherent completed paint.
            with self.server.custom_html_lock:
                if (
                    not self.server.custom_html_ready
                    or self.server.custom_html_source != source
                    or self.server.custom_html_frame_path != frame_path
                ):
                    self.send_response(HTTPStatus.NO_CONTENT)
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/x-chirho-bgra")
            self.send_header("Content-Length", str(len(frame)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-CRS-Sequence", str(seq1))
            self.send_header("X-CRS-Width", str(width))
            self.send_header("X-CRS-Height", str(height))
            self.send_header("X-CRS-Stride", str(stride))
            self.send_header("X-CRS-Pixel-Format", "BGRA_PREMULTIPLIED")
            self.end_headers()
            if self.command != "HEAD":
                try:
                    self.wfile.write(frame)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    self.close_connection = True
            return

        image = QImage(
            frame,
            width,
            height,
            stride,
            QImage.Format.Format_ARGB32_Premultiplied,
        ).copy()
        if image.isNull():
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        payload = QByteArray()
        buffer = QBuffer(payload)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        content_type = "image/webp"
        encoded = image.save(buffer, "WEBP", 90)
        if not encoded:
            payload.clear()
            buffer.close()
            buffer = QBuffer(payload)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            content_type = "image/png"
            encoded = image.save(buffer, "PNG")
        buffer.close()
        if not encoded:
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        body = bytes(payload)

        # Do not publish an encoded frame for a source that changed while the
        # image codec was working.
        with self.server.custom_html_lock:
            if (
                not self.server.custom_html_ready
                or self.server.custom_html_source != source
                or self.server.custom_html_frame_path != frame_path
            ):
                self.send_response(HTTPStatus.NO_CONTENT)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            self.server.custom_html_cache_path = frame_path
            self.server.custom_html_cache_sequence = int(seq1)
            self.server.custom_html_cache_content_type = content_type
            self.server.custom_html_cache_bytes = body

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-CRS-Sequence", str(seq1))
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                self.close_connection = True

    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        query = parse_qs(parsed.query)
        if path.startswith(("/component-worker/", "/component-html/")):
            try:
                runtime = self.server.component_html if path.startswith("/component-html/") else self.server.component_workers
                payload = runtime.acquire(
                    path, str((query.get("client") or [""])[0]),
                    str((query.get("origin") or [""])[0]), self.server.server_port,
                    channel=str((query.get("channel") or ["output"])[0]),
                    motion=json.loads(str((query.get("motion") or ["{}"])[0])[:512]),
                )
                self._json(payload)
            except (ValueError, OSError, json.JSONDecodeError) as error:
                self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
            return
        if path == "/api/state":
            self._json(self.server.state.snapshot())
            return
        if path == "/api/custom-html-audio-state":
            self._serve_custom_html_audio_state()
            return
        if path == "/api/custom-html-frame":
            self._serve_custom_html_frame(query)
            return
        if path == "/api/settings-preview-state":
            token = str((query.get("token") or [""])[0]).strip()
            if not token:
                self._json({"available": False}, HTTPStatus.BAD_REQUEST)
                return
            with self.server.settings_preview_lock:
                state = self.server.settings_preview_states.get(token)
                payload = copy.deepcopy(state) if isinstance(state, dict) else None
            if payload is None:
                self._json({"available": False}, HTTPStatus.NOT_FOUND)
            else:
                if "gradient_preview_timeline" in payload:
                    # Calibrate against response time, not an old draft revision.
                    # A newly started CEF view must join the current draft phase.
                    payload["server_time"] = time.time()
                self._json(payload)
            return
        if path == "/api/health":
            self._json({"ok": True, "version": __version__})
            return
        if path == "/api/obs-html-audio-bridge.js":
            self._serve_file(self.server.root.parent / "obs_html_audio", Path("bridge.js"))
            return
        if path.startswith("/obs-html-audio/"):
            relative = Path(path.removeprefix("/obs-html-audio/"))
            self._serve_obs_audio_asset(relative)
            return
        if path.startswith("/local-html/"):
            relative = Path(path.removeprefix("/local-html/"))
            self._serve_local_prepared_asset(relative)
            return
        if path == "/app-assets/chi_rho_studio_icon.png":
            self._serve_file(
                self.server.root.parent.parent / "assets", Path("chi_rho_studio_icon.png")
            )
            return
        if path.startswith("/user-assets/"):
            relative = Path(path.removeprefix("/user-assets/"))
            self._serve_file(self.server.user_assets_root, relative)
            return
        if path.startswith("/component-assets/guest/"):
            relative = Path(
                path.removeprefix(
                    "/component-assets/guest/"
                )
            )
            guest_root = self.server.guest_components_root
            if guest_root is None:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self._serve_file(
                guest_root,
                relative,
            )
            return

        if path.startswith("/component-assets/installed/"):
            relative = Path(path.removeprefix("/component-assets/installed/"))
            self._serve_file(self.server.installed_components_root, relative)
            return
        if path.startswith("/component-assets/bundled/"):
            relative = Path(path.removeprefix("/component-assets/bundled/"))
            self._serve_file(self.server.bundled_components_root, relative)
            return
        # Compatibility for state/session URLs created before 0.14.14.
        if path.startswith("/template-assets/"):
            relative = Path(path.removeprefix("/template-assets/"))
            self._serve_file(self.server.installed_components_root, relative)
            return
        if path in ("/output", "/output/"):
            role = str((query.get("role") or ["output"])[0]).casefold()
            relative = Path("output_shell.html") if role == "output" else Path("index.html")
        elif path in ("/", "/renderer", "/renderer/"):
            relative = Path("index.html")
        else:
            relative = Path(path.lstrip("/"))
        self._serve_file(self.server.root, relative)

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        path = unquote(urlparse(self.path).path)
        try:
            if path == "/api/settings-preview-capture" and not 0 < int(self.headers.get("Content-Length", "0")) <= MAX_CAPTURE_BYTES:
                raise ValueError("Capture reply is too large")
            payload = self._read_json()
            if path == "/api/settings-preview-capture":
                if not isinstance(payload, dict) or set(payload) != {"token", "request", "revision", "control", "values"}:
                    raise ValueError("Invalid capture reply")
                token = payload["token"]
                if not isinstance(token, str):
                    raise ValueError("Invalid capture token")
                with self.server.settings_preview_lock:
                    pending = self.server.settings_preview_capture_requests.get(token)
                    state = self.server.settings_preview_states.get(token, {})
                    current = bool(pending and pending.get("reply") is None
                        and pending["request"] == payload["request"]
                        and type(payload["revision"]) is int
                        and pending["revision"] == payload["revision"] == state.get("revision")
                        and pending["control"] == payload["control"]
                        and pending["html_url"] == state.get("html_url")
                        and time.monotonic() <= pending["deadline"])
                    if current:
                        control = state.get("settings_preview_capture", {}).get(pending["control"])
                        if not isinstance(control, dict):
                            raise ValueError("Capture capability is no longer available")
                        values = validate_capture_values(control, payload["values"])
                        pending["reply"] = values
                self._json({"ok": True, "current": current})
                return
            if path == "/api/component-worker-release":
                self.server.component_workers.release(str(payload.get("client", "")))
                self.server.component_html.release(str(payload.get("client", "")))
                self._json({"ok": True})
                return
            if path == "/api/settings-preview-duration":
                token = payload.get("token")
                feedback = normalize_duration_feedback(payload)
                if not isinstance(token, str) or not token:
                    raise ValueError("Valid settings preview token required")
                with self.server.settings_preview_lock:
                    state = self.server.settings_preview_states.get(token)
                    if state is None:
                        raise ValueError("Unknown settings preview token")
                    previous = self.server.settings_preview_duration_feedbacks.get(token, {})
                    current = (feedback["revision"] == state.get("revision", -1)
                               and state.get("settings_preview_duration_estimate") is True
                               and feedback["sequence"] > previous.get("sequence", 0))
                    if current:
                        self.server.settings_preview_duration_feedbacks[token] = feedback
                self._json({"ok": True, "current": current})
                return
            if path == "/api/settings-preview-typography":
                token = str(payload.get("token", "")).strip()
                revision = payload.get("revision")
                if not token or isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
                    raise ValueError("Valid settings preview token/revision required")
                sequence = payload.get("sequence")
                if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 1:
                    raise ValueError("Valid typography measurement sequence required")
                metrics = {}
                for name, maximum in (("font_size", 500), ("line_height", 2000)):
                    value = payload.get(name)
                    if (isinstance(value, bool) or not isinstance(value, (int, float))
                            or not math.isfinite(value) or not 0 < value <= maximum):
                        raise ValueError("Invalid fitted typography value")
                    metrics[name] = float(value)
                with self.server.settings_preview_lock:
                    state = self.server.settings_preview_states.get(token)
                    if state is None:
                        raise ValueError("Unknown settings preview token")
                    current = (revision == state.get("revision", -1)
                               and state.get("content_type") in {"bible", "hymn", "text"}
                               and not state.get("settings_preview_as_presentation")
                               and sequence > self.server.settings_preview_typography_feedbacks.get(token, {}).get("sequence", 0))
                    if current:
                        self.server.settings_preview_typography_feedbacks[token] = {
                            "revision": revision, "sequence": sequence, "content_type": state["content_type"], **metrics,
                        }
                self._json({"ok": True, "current": current})
                return
            if path == "/api/settings-preview-card-size":
                token = str(payload.get("token", "")).strip()
                revision = payload.get("revision")
                overflow = payload.get("overflow")
                height = payload.get("height")
                if height is not None and (isinstance(height, bool) or not isinstance(height, int) or not 15 <= height <= 100):
                    raise ValueError("Calculated card height must be an integer from 15 to 100")
                width = payload.get("width")
                if width is not None and (isinstance(width, bool) or not isinstance(width, int) or not 20 <= width <= 100):
                    raise ValueError("Calculated card width must be an integer from 20 to 100")
                if width is not None and height is not None:
                    raise ValueError("Calculate only one card dimension at a time")
                if not token or isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
                    raise ValueError("Valid settings preview token/revision required")
                if not isinstance(overflow, bool):
                    raise ValueError("Card size overflow must be a boolean")
                with self.server.settings_preview_lock:
                    state = self.server.settings_preview_states.get(token)
                    if state is None:
                        raise ValueError("Unknown settings preview token")
                    current = revision == state.get("revision", -1)
                    if current:
                        self.server.settings_preview_card_size_feedbacks[token] = {
                            "revision": revision, "overflow": overflow, **({"height": height} if height is not None else {}), **({"width": width} if width is not None else {}),
                        }
                self._json({"ok": True, "current": current})
                return
            if path == "/api/settings-preview-ready":
                token = str(payload.get("token", "")).strip()
                if not token:
                    raise ValueError("Settings preview token is required")
                revision = int(payload.get("revision", -1))
                if revision < 0:
                    raise ValueError("Settings preview revision must be non-negative")
                with self.server.settings_preview_lock:
                    if token not in self.server.settings_preview_states:
                        raise ValueError("Unknown settings preview token")
                    self.server.settings_preview_ready_revisions[token] = max(
                        int(
                            self.server.settings_preview_ready_revisions.get(
                                token, -1
                            )
                        ),
                        revision,
                    )
                self._json({"ok": True, "revision": revision})
                return
            if path == "/api/continuous-step":
                moved = self.server.state.step_continuous_focus(
                    int(payload.get("direction", 1))
                )
                snapshot = self.server.state.snapshot()
                self._json(
                    {
                        "ok": True,
                        "moved": moved,
                        "active_verse_index": snapshot.get("active_verse_index", 0),
                    }
                )
                return
            if path == "/api/continuous-top":
                moved = self.server.state.return_to_navigation_home()
                snapshot = self.server.state.snapshot()
                self._json(
                    {
                        "ok": True,
                        "moved": moved,
                        "active_verse_index": snapshot.get("active_verse_index", 0),
                    }
                )
                return
            if path == "/api/verse-step":
                moved = self.server.state.step_verse(int(payload.get("direction", 1)))
                snapshot = self.server.state.snapshot()
                self._json(
                    {
                        "ok": True,
                        "moved": moved,
                        "active_verse_index": snapshot.get("active_verse_index", 0),
                    }
                )
                return
            if path == "/api/verse-top":
                moved = self.server.state.return_to_navigation_home()
                snapshot = self.server.state.snapshot()
                self._json(
                    {
                        "ok": True,
                        "moved": moved,
                        "active_verse_index": snapshot.get("active_verse_index", 0),
                    }
                )
                return
            if path == "/api/local-render-ready":
                role = str(payload.get("role", "")).strip().casefold()
                if role not in {"preview", "presentation"}:
                    raise ValueError(f"Unsupported local renderer role: {role}")
                revision = int(payload.get("content_revision", -1))
                if revision < 0:
                    raise ValueError("content_revision must be non-negative")
                with self.server.local_render_ready_lock:
                    self.server.local_render_ready_revisions[role] = max(
                        int(self.server.local_render_ready_revisions.get(role, -1)),
                        revision,
                    )
                self._json({"ok": True, "content_revision": revision})
                return
            if path == "/api/announcement-control":
                action = str(payload.get("action", "")).strip().casefold()
                if action == "play":
                    changed = self.server.state.announcement_play()
                elif action == "pause":
                    changed = self.server.state.announcement_pause()
                elif action == "restart":
                    changed = self.server.state.announcement_restart()
                elif action == "stop":
                    changed = self.server.state.announcement_stop()
                elif action == "seek":
                    changed = self.server.state.announcement_seek(float(payload.get("position", 0)))
                else:
                    raise ValueError(f"Unsupported announcement action: {action}")
                self._json({"ok": True, "changed": changed})
                return
            if path == "/api/announcement-metadata":
                changed = self.server.state.report_announcement_metadata(
                    int(payload.get("playback_revision", -1)),
                    float(payload.get("duration", 0)),
                )
                self._json({"ok": True, "changed": changed})
                return
            if path == "/api/announcement-ended":
                changed = self.server.state.mark_announcement_ended(
                    int(payload.get("playback_revision", -1)),
                    float(payload.get("position", 0)),
                )
                self._json({"ok": True, "changed": changed})
                return
            self.send_error(HTTPStatus.NOT_FOUND)
        except (ValueError, json.JSONDecodeError) as error:
            self._json({"ok": False, "error": str(error)}, HTTPStatus.BAD_REQUEST)


class OutputServerBindError(RuntimeError):
    def __init__(self, port: int, last_port: int, error: OSError):
        self.port = port
        self.last_port = last_port
        self.is_conflict = error.errno == errno.EADDRINUSE
        super().__init__(f"Could not bind Output Server to ports {port}..{last_port}: {error}")


class OutputServer:
    def __init__(
        self,
        root: Path,
        user_assets_root: Path,
        installed_components_root: Path,
        bundled_components_root: Path,
        state: OutputState,
        host="127.0.0.1",
        port=8765,
        auto_select_port=False,
    ):
        self.root = Path(root)
        self.user_assets_root = Path(user_assets_root)
        self.installed_components_root = Path(installed_components_root)
        self.bundled_components_root = Path(bundled_components_root)
        self.guest_components_root: Path | None = None
        self.state = state
        self.host = host
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError("Output Server port must be between 1 and 65535.")
        self.port = port
        self.auto_select_port = bool(auto_select_port)
        self._has_started = False
        self.httpd: SceneHTTPServer | None = None
        self.thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/output"

    def set_guest_components_root(
        self,
        root: Path | None,
    ) -> None:
        """Mount or unmount temporary Guest scene assets."""
        resolved = (
            Path(root).expanduser().resolve()
            if root is not None
            else None
        )
        self.guest_components_root = resolved

        if self.httpd is not None:
            self.httpd.guest_components_root = resolved

    def set_custom_html_mirror(
        self,
        *,
        source: str = "",
        frame_path: Path | None = None,
        ready: bool = False,
    ) -> None:
        """Publish the app-owned CEF framebuffer identity for OBS mirroring."""

        httpd = self.httpd
        if httpd is None:
            return
        normalized_source = str(source or "").strip()
        normalized_path = Path(frame_path).resolve() if frame_path else None
        with httpd.custom_html_lock:
            identity_changed = (
                httpd.custom_html_source != normalized_source
                or httpd.custom_html_frame_path != normalized_path
            )
            httpd.custom_html_source = normalized_source
            httpd.custom_html_frame_path = normalized_path
            httpd.custom_html_ready = bool(ready and normalized_source and normalized_path)
            if identity_changed or not httpd.custom_html_ready:
                httpd.custom_html_audio_state = None
                httpd.custom_html_cache_path = None
                httpd.custom_html_cache_sequence = 0
                httpd.custom_html_cache_content_type = ""
                httpd.custom_html_cache_bytes = b""

    def set_custom_html_audio_state(self, *, source, revision, media, sampled_at) -> None:
        from .html_audio_state import normalized_media_state
        clean = normalized_media_state(media)
        httpd = self.httpd
        if httpd is None or clean is None:
            return
        with httpd.custom_html_lock:
            if not httpd.custom_html_ready or httpd.custom_html_source != source:
                return
            httpd.custom_html_audio_state = {
                "source": source, "revision": revision, "media": clean,
                "sampled_at": sampled_at, "received_at": time.monotonic(),
            }

    def local_render_ready_revision(self, role: str) -> int:
        """Return the latest standard-renderer content revision painted locally."""

        httpd = self.httpd
        normalized = str(role or "").strip().casefold()
        if httpd is None or normalized not in {"preview", "presentation"}:
            return -1
        with httpd.local_render_ready_lock:
            return int(httpd.local_render_ready_revisions.get(normalized, -1))

    def create_settings_preview_channel(self) -> str:
        """Create an isolated draft-state channel for a Settings CEF preview."""

        httpd = self.httpd
        if httpd is None:
            return ""
        token = secrets.token_urlsafe(18)
        with httpd.settings_preview_lock:
            httpd.settings_preview_states[token] = {}
            httpd.settings_preview_ready_revisions[token] = -1
        return token

    def set_settings_preview_state(self, token: str, state: dict) -> bool:
        """Publish draft Appearance state without mutating the live OutputState."""

        httpd = self.httpd
        token = str(token or "").strip()
        if httpd is None or not token or not isinstance(state, dict):
            return False
        with httpd.settings_preview_lock:
            if token not in httpd.settings_preview_states:
                return False
            httpd.settings_preview_states[token] = copy.deepcopy(state)
            httpd.settings_preview_card_size_feedbacks.pop(token, None)
            httpd.settings_preview_typography_feedbacks.pop(token, None)
            httpd.settings_preview_duration_feedbacks.pop(token, None)
            httpd.settings_preview_capture_requests.pop(token, None)
        return True

    def settings_preview_card_size_feedback(self, token: str) -> dict:
        """Read renderer-measured sizing feedback for this isolated preview."""
        httpd = self.httpd
        if httpd is None:
            return {}
        with httpd.settings_preview_lock:
            return dict(httpd.settings_preview_card_size_feedbacks.get(str(token), {}))

    def settings_preview_typography_feedback(self, token: str) -> dict:
        """Read fitted typography without changing card calculations or output."""
        httpd = self.httpd
        if httpd is None:
            return {}
        with httpd.settings_preview_lock:
            return dict(httpd.settings_preview_typography_feedbacks.get(str(token), {}))

    def request_settings_preview_capture(self, token: str, control_id: str) -> str:
        """Ask only this draft channel for one declared capture; no render revision bump."""
        httpd = self.httpd
        if httpd is None:
            return ""
        with httpd.settings_preview_lock:
            state = httpd.settings_preview_states.get(token, {})
            control = state.get("settings_preview_capture", {}).get(control_id)
            if (not isinstance(control, dict) or state.get("content_type") != "announcement"
                    or state.get("media_kind") != "html" or not state.get("html_url")):
                return ""
            request = secrets.token_hex(16)
            public = {"request": request, "revision": state["revision"],
                      "control": control_id, "fields": list(control["preview_capture"]["fields"])}
            httpd.settings_preview_capture_requests[token] = {
                **public, "html_url": state["html_url"],
                "deadline": time.monotonic() + CAPTURE_TIMEOUT, "reply": None,
            }
            state["settings_preview_capture_request"] = public
            return request

    def settings_preview_capture_result(self, token: str, request: str) -> dict:
        httpd = self.httpd
        if httpd is None:
            return {"status": "stale"}
        with httpd.settings_preview_lock:
            pending = httpd.settings_preview_capture_requests.get(token)
            state = httpd.settings_preview_states.get(token, {})
            if (not pending or pending["request"] != request
                    or pending["revision"] != state.get("revision")
                    or pending["html_url"] != state.get("html_url")):
                return {"status": "stale"}
            if time.monotonic() > pending["deadline"]:
                return {"status": "failed"}
            if pending["reply"] is None:
                return {"status": "pending"}
            return {"status": "ok", "values": copy.deepcopy(pending["reply"])}

    def cancel_settings_preview_capture(self, token: str, request: str) -> None:
        httpd = self.httpd
        if httpd is not None:
            with httpd.settings_preview_lock:
                pending = httpd.settings_preview_capture_requests.get(token)
                if pending and pending["request"] == request:
                    httpd.settings_preview_capture_requests.pop(token, None)
                    httpd.settings_preview_states.get(token, {}).pop("settings_preview_capture_request", None)

    def settings_preview_duration_feedback(self, token: str) -> dict:
        """Read advisory visual timing for this isolated preview only."""
        httpd = self.httpd
        if httpd is None:
            return {}
        with httpd.settings_preview_lock:
            return dict(httpd.settings_preview_duration_feedbacks.get(str(token), {}))

    def settings_preview_ready_revision(self, token: str) -> int:
        """Return the latest revision explicitly painted by an isolated preview."""

        httpd = self.httpd
        token = str(token or "").strip()
        if httpd is None or not token:
            return -1
        with httpd.settings_preview_lock:
            return int(
                httpd.settings_preview_ready_revisions.get(token, -1)
            )

    def close_settings_preview_channel(self, token: str) -> None:
        httpd = self.httpd
        token = str(token or "").strip()
        if httpd is None or not token:
            return
        with httpd.settings_preview_lock:
            httpd.settings_preview_states.pop(token, None)
            httpd.settings_preview_ready_revisions.pop(token, None)
            httpd.settings_preview_card_size_feedbacks.pop(token, None)
            httpd.settings_preview_typography_feedbacks.pop(token, None)
            httpd.settings_preview_duration_feedbacks.pop(token, None)
            httpd.settings_preview_capture_requests.pop(token, None)

    def start(self) -> None:
        if self.httpd is not None:
            return
        # Automatic selection is opt-in at initial launch. Recovery after a
        # workspace-operation failure must retain the URL already in use.
        first_port = self.port
        last_port = (
            min(first_port + 9, 65535)
            if self.auto_select_port and not self._has_started
            else first_port
        )
        for candidate in range(first_port, last_port + 1):
            try:
                httpd = SceneHTTPServer(
                    (self.host, candidate),
                    SceneRequestHandler,
                    self.root,
                    self.user_assets_root,
                    self.installed_components_root,
                    self.bundled_components_root,
                    self.state,
                )
            except OSError as error:
                if error.errno == errno.EADDRINUSE and candidate < last_port:
                    continue
                raise OutputServerBindError(first_port, last_port, error) from error
            self.httpd = httpd
            self.port = int(httpd.server_address[1])
            self._has_started = True
            break

        self.thread = threading.Thread(
            target=self.httpd.serve_forever,
            name="chi-rho-studio-output-server",
            daemon=True,
        )
        self.thread.start()

    def prepare_port_change(self, port: int, auto_select_port: bool = False):
        """Reserve a new listening socket while the current output stays live."""
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError("Output Server port must be between 1 and 65535.")
        last_port = min(port + 9, 65535) if auto_select_port else port
        for candidate in range(port, last_port + 1):
            if self.httpd is not None and candidate == self.port:
                return None
            try:
                return SceneHTTPServer(
                    (self.host, candidate), SceneRequestHandler, self.root,
                    self.user_assets_root, self.installed_components_root,
                    self.bundled_components_root, self.state,
                )
            except OSError as error:
                if error.errno == errno.EADDRINUSE and candidate < last_port:
                    continue
                raise OutputServerBindError(port, last_port, error) from error

    def activate_port_change(self, prepared) -> bool:
        """Move the existing server to a reserved socket, retaining its channels."""
        if prepared is None:
            return False
        httpd = self.httpd
        if httpd is None:
            prepared.server_close()
            raise RuntimeError("Output Server is not running.")
        thread = threading.Thread(
            target=httpd.serve_forever,
            name="chi-rho-studio-output-server", daemon=True,
        )
        httpd.shutdown()
        if self.thread is not None:
            self.thread.join(timeout=2.0)
        # Retain the actual HTTPServer object: settings tokens, Guest mounts,
        # mirror identity, locks, and in-flight request references remain valid.
        old_address = httpd.server_address
        old_name, old_port = httpd.server_name, httpd.server_port
        httpd.socket, prepared.socket = prepared.socket, httpd.socket
        httpd.server_address = prepared.server_address
        httpd.server_name, httpd.server_port = prepared.server_name, prepared.server_port
        try:
            thread.start()
        except Exception:
            httpd.socket, prepared.socket = prepared.socket, httpd.socket
            httpd.server_address = old_address
            httpd.server_name, httpd.server_port = old_name, old_port
            prepared.server_close()
            self.thread = threading.Thread(
                target=httpd.serve_forever,
                name="chi-rho-studio-output-server", daemon=True,
            )
            self.thread.start()
            raise
        prepared.server_close()
        self.thread = thread
        self.port = int(httpd.server_address[1])
        with httpd.local_render_ready_lock:
            httpd.local_render_ready_revisions = {"preview": -1, "presentation": -1}
        with httpd.settings_preview_lock:
            httpd.settings_preview_card_size_feedbacks.clear()
            httpd.settings_preview_typography_feedbacks.clear()
            httpd.settings_preview_duration_feedbacks.clear()
            httpd.settings_preview_capture_requests.clear()
            for token in httpd.settings_preview_ready_revisions:
                httpd.settings_preview_ready_revisions[token] = -1
        return True

    def stop(self) -> None:
        httpd = self.httpd
        thread = self.thread
        self.httpd = None
        self.thread = None
        if httpd is None:
            return
        httpd.shutdown()
        httpd.server_close()
        if (
            thread is not None
            and thread is not threading.current_thread()
            and thread.is_alive()
        ):
            thread.join(timeout=2.0)
