"""Exercise download policies and the Qt reply lifecycle without external hosts."""

from __future__ import annotations

import hashlib
from io import BytesIO
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import sys
import tempfile
import threading
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import urllib.request

from chi_rho_studio import download
from chi_rho_studio.bible_catalog import BibleCatalog, BibleCatalogError
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.language_catalog import LanguageCatalog, LanguageCatalogError


URL = "https://catalog.example/bibles.json"


class Signal:
    def __init__(self):
        self.handlers = []

    def connect(self, handler):
        self.handlers.append(handler)

    def emit(self, *args):
        for handler in self.handlers:
            handler(*args)


class Reply:
    def __init__(self, *, status=200, headers=None, body=b"abc", original_length=None, error=None):
        self.status = status
        self.headers = headers or {}
        self.body = body
        self.original_length = original_length
        self.final_error = error
        self.aborted = False
        self.done = False
        self.deleted = False
        self.read_sizes = []
        self.sslErrors = Signal()
        self.metaDataChanged = Signal()
        self.readyRead = Signal()
        self.finished = Signal()

    def attribute(self, key):
        return {"status": self.status, "original_length": self.original_length}.get(key)

    def rawHeader(self, key):
        return self.headers.get(key, b"")

    def rawHeaderPairs(self):
        return [(name.encode("ascii"), value) for name, value in self.headers.items()]

    def setReadBufferSize(self, size):
        self.buffer_limit = size

    def bytesAvailable(self):
        return len(self.body)

    def read(self, length):
        self.read_sizes.append(length)
        chunk, self.body = self.body[:length], self.body[length:]
        return chunk

    def isFinished(self):
        return self.done

    def error(self):
        return self.final_error

    def abort(self):
        self.aborted = True
        self.done = True
        self.finished.emit()

    def deleteLater(self):
        self.deleted = True

    def finish(self):
        self.done = True
        self.finished.emit()


class ReplyTests(unittest.TestCase):
    def transfer(self, reply, output=None, limit=None, dispatch=None):
        output = BytesIO() if output is None else output
        timer = Mock(timeout=Signal())
        loop = Mock()
        loop.exec.side_effect = (
            (lambda: dispatch(timer)) if dispatch is not None
            else (lambda: (reply.readyRead.emit(), reply.finish()))
        )
        attrs = SimpleNamespace(HttpStatusCodeAttribute="status", OriginalContentLengthAttribute="original_length",
                                RedirectPolicyAttribute="redirect", CookieLoadControlAttribute="load",
                                CookieSaveControlAttribute="save")
        request = Mock()
        manager = Mock()
        manager.get.return_value = reply
        core = SimpleNamespace(QEventLoop=lambda: loop, QTimer=lambda: timer,
                               QCoreApplication=Mock(), QEvent=SimpleNamespace(Type=SimpleNamespace(DeferredDelete=1)))
        network = SimpleNamespace(
            QNetworkAccessManager=lambda: manager,
            QNetworkReply=SimpleNamespace(NetworkError=SimpleNamespace(NoError=None)),
            QNetworkRequest=Mock(return_value=request, Attribute=attrs,
                                 RedirectPolicy=SimpleNamespace(ManualRedirectPolicy=1),
                                 LoadControl=SimpleNamespace(Manual=1)))
        with patch.object(download, "_proxy_for_url"):
            try:
                redirect = download._schannel_request(core, network, URL, download._https_parts(URL),
                                                       object(), {"Accept": "application/json"}, 30,
                                                       output, limit, None)
            finally:
                self.assertTrue(reply.deleted)
                self.assertTrue(reply.isFinished())
                self.assertEqual(reply.buffer_limit, download.CHUNK_BYTES)
                self.assertTrue(all(size <= download.CHUNK_BYTES for size in reply.read_sizes))
                manager.deleteLater.assert_called_once()
                timer.stop.assert_called_once()
                timer.deleteLater.assert_called_once()
                core.QCoreApplication.sendPostedEvents.assert_called_once()
                request.setTransferTimeout.assert_called_once_with(30_000)
                request.setRawHeader.assert_any_call(b"Accept-Encoding", b"identity")
        return redirect, output.getvalue()

    def test_chunked_limit_and_declared_length(self):
        large = b"x" * (download.CHUNK_BYTES * 2 + 1)
        _, result = self.transfer(Reply(body=large), limit=len(large))
        self.assertEqual(result, large)
        for headers in ({}, {"Content-Length": str(len(large)).encode()}):
            with self.subTest(headers=headers), self.assertRaises(download.DownloadTooLarge):
                self.transfer(Reply(headers=headers, body=large), limit=len(large) - 1)
        with self.assertRaisesRegex(download.DownloadError, "ended before"):
            self.transfer(Reply(headers={"Content-Length": b"4"}))
        with self.assertRaisesRegex(download.DownloadError, "declared length"):
            self.transfer(Reply(headers={"Content-Length": b"2"}))

    def test_redirect_error_response_and_decompression_leave_sink_empty(self):
        redirect = Reply(status=302, headers={"Location": b"/other"}, body=b"discard me")
        self.assertEqual(self.transfer(redirect), ("/other", b""))
        self.assertEqual(redirect.read_sizes, [])
        for reply, reason in (
            (Reply(status=404), "HTTP 404"),
            (Reply(status=206), "HTTP 206"),
            (Reply(headers={"Content-Encoding": b"gzip"}), "unsupported content encoding"),
            (Reply(original_length=1), "unsupported content encoding"),
        ):
            with self.subTest(reason=reason):
                output = BytesIO()
                with self.assertRaisesRegex(download.DownloadError, reason):
                    self.transfer(reply, output)
                self.assertEqual(output.getvalue(), b"")

    def test_http_error_retains_status_and_headers(self):
        for error in (None, SimpleNamespace(name="ContentAccessDenied")):
            reply = Reply(status=403, headers={"Retry-After": b"60"}, error=error)
            with self.subTest(error=error), self.assertRaises(download.DownloadHTTPError) as caught:
                self.transfer(reply, dispatch=lambda _timer: reply.finish())
            self.assertEqual(caught.exception.code, 403)
            self.assertEqual(caught.exception.headers["retry-after"], "60")

    def test_worker_deadline_aborts_on_the_reply_owner(self):
        reply = Reply()

        def expire(timer):
            download._worker_state.deadline = monotonic() - 1
            timer.timeout.emit()

        with patch.object(download._worker_state, "deadline", None, create=True):
            with self.assertRaises(TimeoutError):
                self.transfer(reply, dispatch=expire)
        self.assertTrue(reply.aborted)
        self.assertEqual(reply.read_sizes, [])

    def test_tls_error_and_disk_failure_abort(self):
        for name in ("HostNameMismatch", "CertificateUntrusted", "CertificateExpired"):
            reply = Reply()
            error = SimpleNamespace(error=lambda: SimpleNamespace(name=name))
            with self.subTest(name=name), self.assertRaisesRegex(download.DownloadError, name):
                self.transfer(reply, dispatch=lambda _timer: reply.sslErrors.emit([error]))
            self.assertTrue(reply.aborted)
            self.assertEqual(reply.read_sizes, [])
        reply = Reply()
        disk = Mock()
        disk.write.side_effect = OSError("disk full")
        with self.assertRaisesRegex(OSError, "disk full"):
            self.transfer(reply, disk)
        self.assertTrue(reply.aborted)

    def test_cancellation_aborts_on_the_reply_owner_and_timeout_cleans_up(self):
        reply = Reply()
        cancelled = threading.Event()

        def cancel(timer):
            cancelled.set()
            timer.timeout.emit()

        with patch.object(download._worker_state, "cancelled", cancelled, create=True):
            with self.assertRaises(download.DownloadCancelled):
                self.transfer(reply, dispatch=cancel)
        self.assertTrue(reply.aborted)
        self.assertEqual(reply.read_sizes, [])
        timeout = Reply(error=SimpleNamespace(name="TimeoutError"))
        with self.assertRaisesRegex(download.DownloadError, "TimeoutError"):
            self.transfer(timeout, dispatch=lambda _timer: timeout.finish())
        self.assertEqual(timeout.read_sizes, [])


class RoutingTests(unittest.TestCase):
    def test_backend_is_selected_early_and_reverified_before_request(self):
        socket = Mock()
        socket.activeBackend.return_value = "schannel"
        qt = SimpleNamespace(QtNetwork=SimpleNamespace(QSslSocket=socket))
        with patch.dict(sys.modules, {"PySide6": qt, "PySide6.QtNetwork": qt.QtNetwork}), \
             patch.object(sys, "platform", "win32"), patch.object(download, "_schannel_initialized", False):
            download.initialize_windows_https()
            self.assertTrue(download._schannel_initialized)
            self.assertEqual(socket.mock_calls[0].args, ("schannel",))
            socket.activeBackend.return_value = "openssl"
            with self.assertRaisesRegex(download.DownloadError, "Schannel is unavailable"):
                download.download_to(URL, BytesIO(), headers={}, timeout=30)

    def test_no_windows_https_fallback_when_schannel_unavailable(self):
        with patch.object(sys, "platform", "win32"), patch.object(download, "_schannel_initialized", False), \
             patch.object(urllib.request, "urlopen") as urllib_open:
            with self.assertRaisesRegex(download.DownloadError, "Schannel is unavailable"):
                download.read_download(URL, headers={}, timeout=1, maximum_bytes=100)
            urllib_open.assert_not_called()

    def test_windows_explicit_file_url_still_loads(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            path.write_bytes(b"catalog")
            with patch.object(sys, "platform", "win32"), patch.object(download, "_download_with_schannel") as qt:
                self.assertEqual(download.read_download(path.as_uri(), headers={}, timeout=1, maximum_bytes=10),
                                 b"catalog")
                qt.assert_not_called()

    def test_windows_development_http_redirect_hands_off_https(self):
        class RedirectHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", URL)
                self.end_headers()

            def log_message(self, *_args):
                pass

        with HTTPServer(("127.0.0.1", 0), RedirectHandler) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with patch.object(sys, "platform", "win32"), patch.dict("os.environ", {"no_proxy": "*"}, clear=True), \
                     patch.object(download, "_download_with_schannel") as qt:
                    headers = {"Accept": "application/json", "Authorization": "local"}
                    download.read_download(f"http://127.0.0.1:{server.server_port}/", headers=headers,
                                           timeout=1, maximum_bytes=100)
                    qt.assert_called_once()
                    self.assertEqual(qt.call_args.args[0], URL)
                    self.assertEqual(qt.call_args.args[2], {"Accept": "application/json"})
            finally:
                server.shutdown()
                thread.join()

    def test_manual_redirect_validates_destination_and_strips_cross_host_secrets(self):
        qt_url = Mock(ParsingMode=SimpleNamespace(StrictMode=1))
        qt_url.return_value.isValid.return_value = True
        qt_url.return_value.userInfo.return_value = ""
        socket = Mock(PeerVerifyMode=SimpleNamespace(VerifyPeer=1))
        socket.activeBackend.return_value = "schannel"
        qt = SimpleNamespace(QtCore=SimpleNamespace(QUrl=qt_url, QCoreApplication=Mock()),
                             QtNetwork=SimpleNamespace(QSslSocket=socket, QSslConfiguration=Mock()))
        with patch.dict(sys.modules, {"PySide6": qt}), patch.object(download, "_schannel_initialized", True), \
             patch.object(download, "_schannel_request", side_effect=["/second", "https://other.example/final", None]) as send:
            download._download_with_schannel(URL, BytesIO(), {"Authorization": "secret", "Accept": "application/json"},
                                             30, 100, None)
            self.assertEqual(send.call_args_list[1].args[5]["Authorization"], "secret")
            self.assertEqual(send.call_args_list[2].args[5], {"Accept": "application/json"})

        for redirect in ("http://other.example/", "file:///etc/passwd", "https://user:pass@other.example/"):
            with self.subTest(redirect=redirect), patch.dict(sys.modules, {"PySide6": qt}), \
                 patch.object(download, "_schannel_initialized", True), \
                 patch.object(download, "_schannel_request", return_value=redirect) as send:
                with self.assertRaises(download.DownloadError):
                    download._download_with_schannel(URL, BytesIO(), {}, 30, 100, None)
                send.assert_called_once()

    def test_explicit_proxy_overrides_system_and_unsupported_does_not_bypass(self):
        types = SimpleNamespace(NoProxy=0, HttpProxy=1, Socks5Proxy=2)
        proxy = Mock(ProxyType=types)
        network = SimpleNamespace(QNetworkProxy=proxy, QNetworkProxyFactory=Mock(), QNetworkProxyQuery=Mock())
        parts = download._https_parts(URL)
        with patch.dict("os.environ", {"https_proxy": "http://user:password@proxy.example:3128"}, clear=True):
            download._proxy_for_url(network, URL, parts)
            proxy.assert_called_with(types.HttpProxy, "proxy.example", 3128, "user", "password")
            network.QNetworkProxyFactory.systemProxyForQuery.assert_not_called()
        with patch.dict("os.environ", {"https_proxy": "https://proxy.example"}, clear=True):
            with self.assertRaisesRegex(download.DownloadError, "configured HTTPS proxy"):
                download._proxy_for_url(network, URL, parts)
            network.QNetworkProxyFactory.systemProxyForQuery.assert_not_called()
        with patch.dict("os.environ", {"https_proxy": "http://proxy.example", "no_proxy": "catalog.example"}, clear=True):
            download._proxy_for_url(network, URL, parts)
            proxy.assert_called_with(types.NoProxy)
        with patch.dict("os.environ", {}, clear=True), patch.object(download, "_windows_direct_route_allowed", return_value=False):
            network.QNetworkProxyFactory.systemProxyForQuery.return_value = [Mock(type=Mock(return_value=types.NoProxy))]
            with self.assertRaisesRegex(download.DownloadError, "despite a configured"):
                download._proxy_for_url(network, URL, parts)

    def test_concurrent_workers_hold_shutdown_until_cleanup(self):
        entered = threading.Barrier(3)
        cancelled = threading.Barrier(3)
        finish = threading.Event()
        results = []

        class HeldResponse(BytesIO):
            headers = {}

            def read1(self, size):
                if self.tell():
                    entered.wait(timeout=5)
                    if not download._worker_state.cancelled.wait(5):
                        raise TimeoutError("test worker cancellation wait elapsed")
                return super().read1(size)

        def worker():
            try:
                with tempfile.TemporaryDirectory() as temp:
                    partial = Path(temp) / "partial"
                    with partial.open("wb") as output, self.assertRaises(download.DownloadCancelled):
                        download.download_to(URL, output, headers={}, timeout=5)
                    self.assertEqual(partial.read_bytes(), b"partial")
                    cancelled.wait(timeout=5)
                    finish.wait(5)
                results.append(not partial.exists())
            except BaseException as error:
                results.append(error)

        with patch.object(sys, "platform", "linux"), \
             patch.object(urllib.request, "urlopen", side_effect=lambda *_args, **_kw: HeldResponse(b"partial")):
            threads = [download.start_download_worker(worker, name=f"download-test-{index}") for index in range(2)]
            try:
                entered.wait(timeout=5)
                self.assertFalse(download.cancel_download_workers())
                cancelled.wait(timeout=5)
                self.assertFalse(download.cancel_download_workers())
            finally:
                finish.set()
                for thread in threads:
                    thread.join(5)
        self.assertTrue(download.cancel_download_workers())
        self.assertEqual(results, [True, True])
        self.assertTrue(all(not thread.is_alive() for thread in threads))


class CallerTests(unittest.TestCase):
    def test_urllib_stream_reports_progress_and_rejects_truncated_http(self):
        payload = b"catalog bytes"

        class CatalogHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload) + (self.path == "/truncated")))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_args):
                pass

        with HTTPServer(("127.0.0.1", 0), CatalogHandler) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with patch.object(sys, "platform", "linux"), patch.dict("os.environ", {"no_proxy": "*"}, clear=True):
                    endpoint = f"http://127.0.0.1:{server.server_port}"
                    output = BytesIO()
                    progress = Mock()
                    download.download_to(endpoint + "/", output, headers={}, timeout=2, progress=progress)
                    self.assertEqual(output.getvalue(), payload)
                    progress.assert_called_once_with(len(payload), len(payload))
                    with self.assertRaisesRegex(download.DownloadError, "ended before"):
                        download.download_to(endpoint + "/truncated", BytesIO(), headers={}, timeout=2)
            finally:
                server.shutdown()
                thread.join()

    def test_refresh_errors_preserve_cache_and_keep_limits(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            for catalog, name, error, byte_limit, seconds in (
                (BibleCatalog(directory / "bible.json"), "bible_catalog", BibleCatalogError, 5, 30),
                (LanguageCatalog(directory / "locale.json"), "language_catalog", LanguageCatalogError, 2, 20),
            ):
                with self.subTest(name=name):
                    catalog.cache_path.write_bytes(b'{"entries":[]}')
                    content = catalog.cache_path.read_bytes()
                    with patch(f"chi_rho_studio.{name}.read_download", side_effect=download.DownloadTooLarge) as fetch:
                        with self.assertRaises(error):
                            catalog.refresh_from_url(URL)
                    self.assertEqual(catalog.cache_path.read_bytes(), content)
                    self.assertEqual(fetch.call_args.kwargs["maximum_bytes"], byte_limit * 1024 * 1024)
                    self.assertEqual(fetch.call_args.kwargs["timeout"], seconds)

    def test_language_pack_size_and_hash_checks_remain_after_transfer(self):
        data = b"{}"
        catalog = LanguageCatalog(Path("unused"))
        entry = {"download_url": URL, "locale": "nl-NL", "file_size": len(data) + 1}
        with patch("chi_rho_studio.language_catalog.read_download", return_value=data) as fetch:
            with self.assertRaisesRegex(LanguageCatalogError, "size does not match"):
                catalog.download_locale(entry)
            entry.update(file_size=len(data), sha256=hashlib.sha256(data + b"!").hexdigest())
            with self.assertRaisesRegex(LanguageCatalogError, "checksum does not match"):
                catalog.download_locale(entry)
        self.assertEqual(fetch.call_args.kwargs["timeout"], 20)
        self.assertEqual(fetch.call_args.kwargs["maximum_bytes"], 2 * 1024 * 1024)

    def test_bible_failed_transfer_removes_partial_file_before_parsing(self):
        paths = []

        def partial(_url, output, **options):
            paths.append(Path(output.name))
            output.write(b"incomplete")
            self.assertEqual(options["timeout"], 90)
            raise download.DownloadError("incomplete")

        with tempfile.TemporaryDirectory() as temp:
            db = BibleDatabase(Path(temp) / "bibles.sqlite")
            with patch("chi_rho_studio.database.download_to", side_effect=partial), \
                 patch("chi_rho_studio.database.package_sha256") as inspect:
                with self.assertRaisesRegex(download.DownloadError, "incomplete"):
                    db.import_catalog_bible({"downloadable": True, "download_url": URL})
                inspect.assert_not_called()
            self.assertFalse(paths[0].exists())
            self.assertFalse(paths[0].parent.exists())


if __name__ == "__main__":
    unittest.main()
