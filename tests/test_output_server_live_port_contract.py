"""Reserve-before-switch, retained channels, and local CEF reconnection."""
import ast
import errno
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import runpy
import socket
import threading
from types import SimpleNamespace
from urllib.request import urlopen

# Reuse the Qt-free server extraction and the Settings widget test harness.
base = runpy.run_path(str(Path(__file__).with_name('test_output_server_port_contract.py')))
OutputServer, BindError = base['OutputServer'], base['BindError']
namespace = base['namespace']
ROOT = base['ROOT']

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'output stays live'
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *_args):
        pass

class LiveHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True
    def __init__(self, address, handler, *_args):
        super().__init__(address, handler)
        self.local_render_ready_lock = threading.RLock()
        self.local_render_ready_revisions = {'preview': 5, 'presentation': 5}
        self.settings_preview_lock = threading.RLock()
        self.settings_preview_states = {'test-token': {'title': 'draft'}}
        self.settings_preview_ready_revisions = {'test-token': 5}
        self.guest_components_root = ROOT / 'guest'
        self.custom_html_source = 'file:///scene.html'

namespace.update(SceneHTTPServer=LiveHTTPServer, SceneRequestHandler=Handler)
def free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]

server = OutputServer(ROOT, ROOT, ROOT, ROOT, object(), port=free_port())
server.start()
try:
    original_url = server.url
    original_httpd = server.httpd
    with socket.socket() as occupied:
        occupied.bind(('127.0.0.1', 0))
        occupied.listen()
        try:
            server.prepare_port_change(occupied.getsockname()[1])
        except BindError:
            pass
        else:
            raise AssertionError('Occupied port passed validation')
        assert server.url == original_url
        assert urlopen(server.url, timeout=2).read() == b'output stays live'
    prepared = server.prepare_port_change(free_port())
    new_port = prepared.server_address[1]
    # The reservation is an actual bind, not a probe that releases the port.
    with socket.socket() as thief:
        try:
            thief.bind(('127.0.0.1', new_port))
        except OSError as error:
            assert error.errno == errno.EADDRINUSE
        else:
            raise AssertionError('Reserved port could be stolen')
    assert urlopen(original_url, timeout=2).read() == b'output stays live'
    assert server.activate_port_change(prepared)
    assert server.httpd is original_httpd
    assert server.port == new_port
    assert server.httpd.settings_preview_states['test-token']['title'] == 'draft'
    assert server.httpd.guest_components_root == ROOT / 'guest'
    assert server.httpd.custom_html_source == 'file:///scene.html'
    assert server.httpd.local_render_ready_revisions['preview'] == -1
    assert server.httpd.settings_preview_ready_revisions['test-token'] == -1
    assert urlopen(server.url, timeout=2).read() == b'output stays live'
    assert server.prepare_port_change(server.port) is None
    assert server.activate_port_change(None) is False
    with socket.socket() as released:
        released.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        released.bind(('127.0.0.1', int(original_url.split(':')[2].split('/')[0])))
finally:
    server.stop()

# Invoke the actual CEF manager reconnection method with recording sessions.
cef_tree = ast.parse((ROOT / 'chi_rho_studio/cef_custom_html.py').read_text())
manager = next(n for n in cef_tree.body if isinstance(n, ast.ClassDef) and n.name == 'CefCustomHtmlManager')
methods = [n for n in manager.body if isinstance(n, ast.FunctionDef) and n.name in {'set_server_url', '_scene_url'}]
record = {}
exec(compile(ast.Module(body=methods, type_ignores=[]), '<CEF reconnect>', 'exec'), record)
class Session:
    def __init__(self):
        self.loads = []
    def show_url(self, url, **options):
        self.loads.append((url, options))
class Host:
    role = 'presentation'
old = 'http://127.0.0.1:8765/output'
new = 'http://127.0.0.1:8766/output'
preview, warm, extra = Session(), Session(), Session()
settings_host = SimpleNamespace(_preview_url=old+'?role=settings-preview&settings_token=test',
    _waiting_for_ready=False, session=Session())
muting_host = SimpleNamespace(_preview_url=old+'?role=settings-preview&settings_token=muting',
    _waiting_for_ready=True, session=Session())
thumb_urls = []
instance = SimpleNamespace(server_url=old, preview_scene_session=preview,
    presentation_scene_session=warm, _scene_sessions={Host(): extra},
    _settings_preview_hosts=[settings_host, muting_host],
    queue_thumbnail_renderer=SimpleNamespace(set_server_url=thumb_urls.append),
    sync_presentation_audio_policy=lambda: None)
instance._scene_url = lambda role: record['_scene_url'](instance, role)
record['set_server_url'](instance, new)
assert preview.loads == [(new+'?role=preview&native_video=1', {'force_reload': True})]
assert warm.loads == [(new+'?role=presentation&native_video=1', {'force_reload': True})]
assert extra.loads == warm.loads
assert settings_host.session.loads[0][0].startswith(new)
assert not muting_host.session.loads and muting_host._preview_url.startswith(new)
assert thumb_urls == [new]
record['set_server_url'](instance, new)
assert len(preview.loads) == 1
# Apply Port uses the reserved socket, updates both labels, and saves only
# after validation. An occupied-port failure does not persist the failed choice.
import tempfile
ui = base['ui_namespace']
messages = []
class Boxes:
    @staticmethod
    def warning(*args):
        messages.append(('warning', args[-1]))
    @staticmethod
    def information(*args):
        messages.append(('information', args[-1]))
    @staticmethod
    def critical(*args):
        messages.append(('critical', args[-1]))
ui.update(OutputServerBindError=BindError, QMessageBox=Boxes)
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    server = OutputServer(ROOT, ROOT, ROOT, ROOT, object(), port=free_port())
    server.start()
    dialog = ui['PortDialog']()
    try:
        reconnects = []
        dialog.workspace = SimpleNamespace(paths=SimpleNamespace(root=root))
        dialog.translator = base['Translator']()
        dialog.parent_window = SimpleNamespace(server=server,
            url_label=base['QLabel'](server.url+'?role=output'),
            cef_custom_html=SimpleNamespace(set_server_url=reconnects.append))
        page = dialog._browser_output_page()
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            occupied.listen()
            dialog.browser_output_port_spin.setValue(occupied.getsockname()[1])
            before = server.url
            dialog._apply_browser_output_port()
            assert messages[-1][0] == 'warning'
            assert server.url == before and not reconnects
            assert not (root / 'browser_output.json').exists()
            assert dialog.browser_output_port_spin.value() == server.port
        chosen = free_port()
        dialog.browser_output_port_spin.setValue(chosen)
        dialog._apply_browser_output_port()
        assert server.port == chosen
        assert reconnects == [server.url]
        assert dialog.parent_window.url_label.text() == server.url+'?role=output'
        assert dialog.browser_output_url_label.text() == dialog.parent_window.url_label.text()
        assert base['settings'].load_output_server_settings(root)['port'] == chosen
        assert messages[-1][0] == 'information'
        assert urlopen(server.url, timeout=2).read() == b'output stays live'
        # Refresh discards pending edits, including an automatic fallback's
        # requested port, and displays the actual listening port.
        dialog.browser_output_port_spin.setValue(chosen + 1)
        dialog._refresh_browser_output_port_controls()
        assert dialog.browser_output_port_spin.value() == chosen
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            occupied.listen()
            requested = occupied.getsockname()[1]
            dialog.browser_output_port_spin.setValue(requested)
            dialog.browser_output_auto_port_check.setChecked(True)
            dialog._apply_browser_output_port()
            assert server.port != requested and server.auto_select_port
            assert dialog.browser_output_port_spin.value() == server.port
            assert base['settings'].load_output_server_settings(root)['port'] == server.port
        # Restoring an occupied default cannot disturb current output or save
        # a failed choice; retrying after release applies the default directly.
        with socket.socket() as occupied_default:
            occupied_default.bind(('127.0.0.1', 8765))
            occupied_default.listen()
            previous_url = server.url
            previous_settings = base['settings'].load_output_server_settings(root)
            dialog._restore_browser_output_defaults()
            assert server.url == previous_url
            assert dialog.browser_output_port_spin.value() == server.port
            assert dialog.browser_output_auto_port_check.isChecked()
            assert base['settings'].load_output_server_settings(root) == previous_settings
        dialog._restore_browser_output_defaults()
        assert server.port == 8765 and not server.auto_select_port
        assert dialog.browser_output_port_spin.value() == 8765
        assert base['settings'].load_output_server_settings(root) == {
            'port': 8765, 'auto_select_port': False,
        }
        assert urlopen(server.url, timeout=2).read() == b'output stays live'
    finally:
        server.stop()
        dialog.close()
print('Output Server live port contract tests passed.')
