"""Transport for catalog and package GETs. Validation belongs to each caller."""

from __future__ import annotations

from io import BytesIO
import math
import sys
import threading
from time import monotonic
from urllib.parse import unquote, urljoin, urlsplit
import urllib.request


CHUNK_BYTES = 128 * 1024
MAX_REDIRECTS = 10
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
PUBLIC_REDIRECT_HEADERS = {"accept", "user-agent"}


class DownloadError(OSError):
    """A transfer failed before a complete response could be delivered."""


class DownloadTooLarge(DownloadError):
    pass


class DownloadCancelled(DownloadError):
    pass


class DownloadHTTPError(DownloadError):
    def __init__(self, code: int, headers: dict[str, str]):
        super().__init__(f"Download server returned HTTP {code}.")
        self.code = code
        self.headers = headers


class _RedirectToHttps(Exception):
    pass


class _WindowsHttpsHandoff(urllib.request.HTTPSHandler):
    def __init__(self):
        # Suppress the stock HTTPS handler without creating an OpenSSL context.
        urllib.request.AbstractHTTPHandler.__init__(self)

    def https_request(self, request):
        raise _RedirectToHttps(request.full_url)


_workers: dict[threading.Thread, threading.Event] = {}
_workers_lock = threading.Lock()
_worker_state = threading.local()
_schannel_initialized = False


def start_download_worker(target, *, name: str, deadline: float | None = None) -> threading.Thread:
    """Track the whole operation, including post-download validation or install."""
    cancelled = threading.Event()

    def run():
        _worker_state.cancelled = cancelled
        _worker_state.deadline = deadline
        target()

    thread = threading.Thread(target=run, name=name, daemon=True)
    with _workers_lock:
        for finished in [worker for worker in _workers if not worker.is_alive()]:
            del _workers[finished]
        _workers[thread] = cancelled
        thread.start()
    return thread


def cancel_download_workers(*, wait: bool = False) -> bool:
    """Request cancellation. A nonblocking caller must defer shutdown if busy."""
    with _workers_lock:
        workers = tuple(_workers)
        for cancelled in _workers.values():
            cancelled.set()
    if wait:
        for worker in workers:
            worker.join()
    with _workers_lock:
        for finished in [worker for worker in _workers if not worker.is_alive()]:
            del _workers[finished]
        return not _workers


def _check_cancelled() -> None:
    cancelled = getattr(_worker_state, "cancelled", None)
    if cancelled is not None and cancelled.is_set():
        raise DownloadCancelled("Download cancelled.")
    deadline = getattr(_worker_state, "deadline", None)
    if deadline is not None and monotonic() >= deadline:
        raise TimeoutError("Download timed out.")


def initialize_windows_https() -> None:
    """Called on app entry before Qt TLS initialization. Offline use needs no TLS."""
    global _schannel_initialized
    if sys.platform != "win32":
        return
    try:
        from PySide6.QtNetwork import QSslSocket

        _schannel_initialized = bool(
            QSslSocket.setActiveBackend("schannel")
            and QSslSocket.activeBackend() == "schannel"
            and QSslSocket.supportsSsl()
        )
    except (ImportError, OSError, AttributeError, RuntimeError):
        _schannel_initialized = False


def read_download(url, *, headers, timeout, maximum_bytes) -> bytes:
    body = BytesIO()
    download_to(url, body, headers=headers, timeout=timeout, maximum_bytes=maximum_bytes)
    return body.getvalue()


def download_to(url, output, *, headers, timeout, maximum_bytes=None, progress=None) -> None:
    _check_cancelled()
    if sys.platform == "win32" and urlsplit(url).scheme == "https":
        _download_with_schannel(url, output, headers, timeout, maximum_bytes, progress)
        return

    request = urllib.request.Request(url, headers=headers)
    opener = urllib.request.urlopen
    if sys.platform == "win32":
        opener = urllib.request.build_opener(_WindowsHttpsHandoff()).open
    try:
        response = opener(request, timeout=timeout)
    except _RedirectToHttps as redirect:
        public_headers = {key: value for key, value in headers.items() if key.lower() in PUBLIC_REDIRECT_HEADERS}
        _download_with_schannel(redirect.args[0], output, public_headers, timeout, maximum_bytes, progress)
        return
    with response:
        total = _content_length(response.headers.get("Content-Length"), maximum_bytes)
        received = 0
        # read1 returns available data without waiting to fill a whole chunk.
        # File URL responses need only the ordinary read method.
        read = getattr(response, "read1", response.read)
        while True:
            _check_cancelled()
            chunk = read(_read_size(received, maximum_bytes))
            if not chunk:
                break
            received = _write_chunk(output, chunk, received, total, maximum_bytes, progress)
        _check_cancelled()
        _check_complete(received, total)


def _content_length(value, maximum_bytes):
    if value in (None, "", b""):
        return None
    try:
        value = value.strip()
        if not value.isascii() or not value.isdigit():
            raise ValueError
        total = int(value)
    except (AttributeError, ValueError):
        raise DownloadError("Invalid HTTP Content-Length.") from None
    if maximum_bytes is not None and total > maximum_bytes:
        raise DownloadTooLarge("Download exceeds its size limit.")
    return total


def _read_size(received, maximum_bytes):
    return CHUNK_BYTES if maximum_bytes is None else min(CHUNK_BYTES, maximum_bytes - received + 1)


def _write_chunk(output, chunk, received, total, maximum_bytes, progress):
    _check_cancelled()
    received += len(chunk)
    if maximum_bytes is not None and received > maximum_bytes:
        raise DownloadTooLarge("Download exceeds its size limit.")
    if total is not None and received > total:
        raise DownloadError("HTTP response exceeds its declared length.")
    if output.write(chunk) != len(chunk):
        raise DownloadError("Could not write the complete download.")
    if progress is not None and total:
        progress(received, total)
    return received


def _check_complete(received, total):
    if total is not None and received != total:
        raise DownloadError("HTTP response ended before its declared length.")


def _https_parts(url):
    if not url or "\\" in url or any(ord(character) <= 32 or ord(character) == 127 for character in url):
        raise DownloadError("Invalid HTTPS download address.")
    try:
        parts = urlsplit(url)
        if parts.scheme == "https" and parts.hostname and parts.username is None and parts.port != 0:
            return parts
    except ValueError:
        pass
    raise DownloadError("Downloads must use HTTPS addresses without embedded credentials.")


def _proxy_for_url(QtNetwork, qt_url, parts):
    # Honor urllib's HTTPS environment override and NO_PROXY matching. Use
    # Windows' proxy discovery for other requests without changing Qt globals.
    proxy_class = QtNetwork.QNetworkProxy
    types = proxy_class.ProxyType
    environment = urllib.request.getproxies_environment()
    if urllib.request.proxy_bypass_environment(parts.netloc, environment):
        return proxy_class(types.NoProxy)
    explicit = environment.get("https")
    if explicit:
        try:
            proxy = urlsplit(explicit if "://" in explicit else f"http://{explicit}")
            if (proxy.scheme != "http" or not proxy.hostname or proxy.port == 0
                    or proxy.path not in ("", "/") or proxy.query or proxy.fragment
                    or any(ord(character) <= 32 or ord(character) == 127 for character in explicit)
                    or "\\" in explicit):
                raise ValueError
            return proxy_class(types.HttpProxy, proxy.hostname.encode("idna").decode("ascii"),
                               proxy.port or 80, unquote(proxy.username or ""), unquote(proxy.password or ""))
        except (ValueError, UnicodeError):
            raise DownloadError("The configured HTTPS proxy is unsupported.") from None

    candidates = QtNetwork.QNetworkProxyFactory.systemProxyForQuery(QtNetwork.QNetworkProxyQuery(qt_url))
    supported = (types.NoProxy, types.HttpProxy, types.Socks5Proxy)
    if not candidates or candidates[0].type() not in supported:
        raise DownloadError("Windows did not provide a usable proxy route for the download.")
    if candidates[0].type() == types.NoProxy and not _windows_direct_route_allowed(parts.netloc):
        raise DownloadError("Windows returned a direct route despite a configured HTTPS proxy or proxy script.")
    # The OS selects the first route. A failed proxy must not retry directly.
    return candidates[0]


def _windows_direct_route_allowed(authority):
    import winreg

    # Qt can return NoProxy when an explicitly configured PAC is unavailable
    # as well as when it intentionally returns DIRECT. Require an explicit
    # bypass for such a direct route. Automatic discovery alone is not a PAC.
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, key_path) as key:
                if winreg.QueryValueEx(key, "AutoConfigURL")[0]:
                    return False
        except FileNotFoundError:
            continue
        except OSError:
            return False
    configured = urllib.request.getproxies_registry().get("https")
    return not configured or urllib.request.proxy_bypass_registry(authority)


def _download_with_schannel(url, output, headers, timeout, maximum_bytes, progress):
    if not _schannel_initialized:
        raise DownloadError("Windows Schannel is unavailable. HTTPS downloads require Schannel.")
    try:
        from PySide6 import QtCore, QtNetwork

        active = QtNetwork.QSslSocket.activeBackend()
        supported = QtNetwork.QSslSocket.supportsSsl()
    except (ImportError, OSError, AttributeError, RuntimeError):
        raise DownloadError("Windows Schannel is unavailable. HTTPS downloads require Schannel.") from None
    if active != "schannel" or not supported:
        raise DownloadError("Windows Schannel is unavailable. HTTPS downloads require Schannel.")
    if QtCore.QCoreApplication.instance() is None:
        raise DownloadError("Windows HTTPS downloads require a running Qt application.")

    configuration = QtNetwork.QSslConfiguration.defaultConfiguration()
    configuration.setPeerVerifyMode(QtNetwork.QSslSocket.PeerVerifyMode.VerifyPeer)
    for hop in range(MAX_REDIRECTS + 1):
        _check_cancelled()
        parts = _https_parts(url)
        qt_url = QtCore.QUrl(url, QtCore.QUrl.ParsingMode.StrictMode)
        if not qt_url.isValid() or not qt_url.host() or qt_url.userInfo():
            raise DownloadError("Invalid HTTPS download address.")
        redirect = _schannel_request(QtCore, QtNetwork, qt_url, parts, configuration,
                                     headers, timeout, output, maximum_bytes, progress)
        if redirect is None:
            return
        if hop == MAX_REDIRECTS:
            break
        target = urljoin(url, redirect)
        destination = _https_parts(target)
        if (parts.hostname, parts.port or 443) != (destination.hostname, destination.port or 443):
            headers = {key: value for key, value in headers.items() if key.lower() in PUBLIC_REDIRECT_HEADERS}
        url = target
    raise DownloadError("Too many HTTPS redirects.")


def _schannel_request(QtCore, QtNetwork, url, parts, configuration,
                      headers, timeout, output, maximum_bytes, progress):
    # The existing download worker is a Python thread. Constructing QEventLoop
    # installs its Qt dispatcher. All the QObjects below live on that thread.
    loop = QtCore.QEventLoop()
    manager = QtNetwork.QNetworkAccessManager()
    manager.setProxy(_proxy_for_url(QtNetwork, url, parts))
    request = QtNetwork.QNetworkRequest(url)
    attributes = QtNetwork.QNetworkRequest.Attribute
    request.setSslConfiguration(configuration)
    request.setAttribute(attributes.RedirectPolicyAttribute,
                         QtNetwork.QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
    request.setAttribute(attributes.CookieLoadControlAttribute, QtNetwork.QNetworkRequest.LoadControl.Manual)
    request.setAttribute(attributes.CookieSaveControlAttribute, QtNetwork.QNetworkRequest.LoadControl.Manual)
    request.setTransferTimeout(max(1, math.ceil(timeout * 1000)))
    for name, value in headers.items():
        request.setRawHeader(name.encode("ascii"), value.encode("utf-8"))
    # Qt disables automatic decompression when Accept-Encoding is supplied.
    # Use identity so lengths and package digests refer to the bytes written.
    request.setRawHeader(b"Accept-Encoding", b"identity")

    reply = None
    timer = QtCore.QTimer()
    received = 0
    total = None
    headers_checked = False
    redirect = None
    failure = None

    def fail(error):
        nonlocal failure
        if failure is None:
            failure = error
            reply.abort()
            loop.quit()

    def check_cancellation():
        try:
            _check_cancelled()
        except (DownloadCancelled, TimeoutError) as error:
            fail(error)

    def reject_tls(errors):
        fail(DownloadError("TLS certificate verification failed: " +
                           ", ".join(error.error().name for error in errors)))

    def http_status_error(status):
        headers = {
            bytes(name).decode("latin-1").lower(): bytes(value).decode("latin-1")
            for name, value in reply.rawHeaderPairs()
        }
        return DownloadHTTPError(status, headers)

    def drain():
        nonlocal received, total, headers_checked, redirect
        if failure is not None or redirect is not None:
            return
        try:
            _check_cancelled()
            status = reply.attribute(attributes.HttpStatusCodeAttribute)
            if status is None:
                return
            if status in REDIRECT_STATUSES:
                redirect = bytes(reply.rawHeader("Location")).decode("ascii")
                if not redirect or "\\" in redirect or any(ord(char) <= 32 or ord(char) == 127 for char in redirect):
                    raise DownloadError("Invalid HTTPS redirect address.")
                # Intentional abort: do not read or wait for the redirect body.
                reply.abort()
                loop.quit()
                return
            if status != 200:
                raise http_status_error(status)
            if not headers_checked:
                encoding = bytes(reply.rawHeader("Content-Encoding")).strip().lower()
                if encoding not in (b"", b"identity") or reply.attribute(attributes.OriginalContentLengthAttribute) is not None:
                    raise DownloadError("The server returned an unsupported content encoding.")
                total = _content_length(bytes(reply.rawHeader("Content-Length")), maximum_bytes)
                headers_checked = True
            while reply.bytesAvailable():
                chunk = bytes(reply.read(_read_size(received, maximum_bytes)))
                if not chunk:
                    raise DownloadError("Could not read the HTTP response.")
                received = _write_chunk(output, chunk, received, total, maximum_bytes, progress)
        except Exception as error:
            fail(error)

    try:
        _check_cancelled()
        reply = manager.get(request)
        reply.setReadBufferSize(CHUNK_BYTES)
        reply.sslErrors.connect(reject_tls)
        reply.metaDataChanged.connect(drain)
        reply.readyRead.connect(drain)
        reply.finished.connect(loop.quit)
        timer.timeout.connect(check_cancellation)
        timer.start(50)
        if not reply.isFinished():
            loop.exec()
        if failure is not None:
            raise failure
        _check_cancelled()
        if redirect is not None:
            return redirect
        if reply.error() != QtNetwork.QNetworkReply.NetworkError.NoError:
            status = reply.attribute(attributes.HttpStatusCodeAttribute)
            if status is not None and status != 200:
                raise http_status_error(status)
            raise DownloadError(f"Windows HTTPS request failed: {reply.error().name}.")
        drain()
        if failure is not None:
            raise failure
        if redirect is not None:
            return redirect
        if not headers_checked:
            raise DownloadError("The server did not return an HTTP response.")
        _check_complete(received, total)
        return None
    finally:
        timer.stop()
        if reply is not None:
            if not reply.isFinished():
                reply.abort()
            reply.deleteLater()
        timer.deleteLater()
        manager.deleteLater()
        # Flush deferred deletion before this worker's local dispatcher exits.
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
