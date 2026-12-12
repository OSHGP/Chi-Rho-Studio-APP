"""Exercise port binding and workspace persistence without starting Qt/CEF."""
import ast
import errno
import importlib.util
import json
from pathlib import Path
import socket
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'output_port_settings', ROOT / 'chi_rho_studio/output_server_settings.py'
)
settings = importlib.util.module_from_spec(spec)
spec.loader.exec_module(settings)

# Isolate the server classes from renderer imports; use real TCP binding below.
source = (ROOT / 'chi_rho_studio/server.py').read_text(encoding='utf-8')
tree = ast.parse(source)
classes = [node for node in tree.body if isinstance(node, ast.ClassDef)
           and node.name in {'OutputServerBindError', 'OutputServer'}]
namespace = {'Path': Path, 'threading': threading, 'errno': errno,
             'OutputState': object, 'SceneRequestHandler': BaseHTTPRequestHandler}
exec(compile(ast.Module(body=classes, type_ignores=[]), '<server classes>', 'exec'), namespace)
OutputServer = namespace['OutputServer']
BindError = namespace['OutputServerBindError']

class TestHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    def __init__(self, address, handler, *_args):
        super().__init__(address, handler)

namespace['SceneHTTPServer'] = TestHTTPServer

def server(port, automatic=False):
    return OutputServer(ROOT, ROOT, ROOT, ROOT, object(), port=port,
                        auto_select_port=automatic)

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory)
    assert settings.load_output_server_settings(path) == {'port': 8765, 'auto_select_port': False}
    session = path / 'session.json'
    session.write_text('{"queue": ["host"]}')
    before = session.read_bytes()
    settings.save_output_server_settings(path, {'port': 8766, 'auto_select_port': True})
    assert settings.load_output_server_settings(path) == {'port': 8766, 'auto_select_port': True}
    assert session.read_bytes() == before
    for bad in (0, 65536, True, '8766', None):
        assert settings.normalize_output_server_settings({'port': bad})['port'] == 8765
    assert settings.normalize_output_server_settings({'auto_select_port': 'false'})['auto_select_port'] is False
    (path / 'browser_output.json').write_text('{invalid')
    assert settings.load_output_server_settings(path)['port'] == 8765

# Hold a port to reproduce Guest-first / Host-second startup.
with socket.socket() as occupied:
    occupied.bind(('127.0.0.1', 0))
    occupied.listen()
    port = occupied.getsockname()[1]
    fixed = server(port)
    try:
        fixed.start()
    except BindError as error:
        assert error.is_conflict and error.port == port and error.last_port == port
    else:
        raise AssertionError('Fixed port silently changed')
    assert fixed.port == port and fixed.httpd is None and fixed.thread is None
    automatic = server(port, True)
    try:
        automatic.start()
        actual = automatic.port
        assert port < actual <= min(port + 9, 65535)
        assert automatic.url == f'http://127.0.0.1:{actual}/output'
        httpd = automatic.httpd
        automatic.start()
        assert automatic.httpd is httpd
    finally:
        automatic.stop()
    # Recovery must retain its selected port even though auto selection is on.
    with socket.socket() as recovery_conflict:
        recovery_conflict.bind(('127.0.0.1', actual))
        recovery_conflict.listen()
        try:
            automatic.start()
        except BindError as error:
            assert error.port == actual and error.last_port == actual
        else:
            raise AssertionError('Restart changed an already published URL')
    automatic.start()
    assert automatic.port == actual
    automatic.stop()

# Retry address-in-use only, and never go beyond TCP's port range.
attempts = []
def fail(address, *_args):
    attempts.append(address[1])
    raise OSError(errno.EADDRINUSE, 'in use')
namespace['SceneHTTPServer'] = fail
try:
    server(65535, True).start()
except BindError:
    pass
assert attempts == [65535]
attempts.clear()
try:
    server(8765, True).start()
except BindError as error:
    assert error.last_port == 8774
assert attempts == list(range(8765, 8775))
attempts.clear()
def denied(address, *_args):
    attempts.append(address[1])
    raise OSError(errno.EACCES, 'denied')
namespace['SceneHTTPServer'] = denied
try:
    server(8765, True).start()
except BindError as error:
    assert not error.is_conflict
assert attempts == [8765]

main = (ROOT / 'chi_rho_studio/main_window.py').read_text(encoding='utf-8')
assert 'self._start_output_server()' in main
assert 'dialog._save_browser_output_port_settings()' not in main
values_start = main.index('    def values(self) -> dict:', main.index('class SettingsDialog'))
values_end = main.index('\n\nclass MainWindow', values_start)
assert 'auto_select_port' not in main[values_start:values_end]
for locale in ('en-US', 'ru-RU'):
    data = json.loads((ROOT / f'locales/{locale}.json').read_text(encoding='utf-8'))
    for key in ('port', 'auto_port', 'port_note', 'port_conflict', 'recovery_failed'):
        assert data['settings']['browser_output'][key]
# Exercise the actual Settings page widgets without importing the full app.
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from types import SimpleNamespace
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QApplication, QDialog, QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QGroupBox, QLabel, QSizePolicy, QPushButton, QSpinBox, QCheckBox, QMessageBox,
)
class Translator:
    def tr(self, _key, fallback, **values):
        return fallback.format(**values)
main_tree = ast.parse(main)
dialog_node = next(n for n in main_tree.body if isinstance(n, ast.ClassDef) and n.name == 'SettingsDialog')
methods = [n for n in dialog_node.body if isinstance(n, ast.FunctionDef) and n.name in {
    '_browser_output_url', '_copy_browser_output_url', '_browser_output_page',
    '_save_browser_output_port_settings', '_apply_browser_output_port',
    '_restore_browser_output_defaults', '_refresh_browser_output_port_controls',
}]
ui_namespace = dict(globals())
ui_namespace.update(DEFAULT_OUTPUT_PORT=settings.DEFAULT_OUTPUT_PORT,
                    load_output_server_settings=settings.load_output_server_settings,
                    save_output_server_settings=settings.save_output_server_settings)
exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(name='PortDialog', bases=[ast.Name(id='QDialog', ctx=ast.Load())],
     keywords=[], body=methods, decorator_list=[])], type_ignores=[])), '<port widgets>', 'exec'), ui_namespace)
app = QApplication.instance() or QApplication([])
with tempfile.TemporaryDirectory() as directory:
    workspace = Path(directory)
    dialog = ui_namespace['PortDialog']()
    dialog.workspace = SimpleNamespace(paths=SimpleNamespace(root=workspace))
    dialog.translator = Translator()
    dialog.parent_window = SimpleNamespace(server=SimpleNamespace(url='http://127.0.0.1:8765/output', port=8765, auto_select_port=False))
    page = dialog._browser_output_page()
    assert dialog.browser_output_port_spin.value() == 8765
    assert not dialog.browser_output_auto_port_check.isChecked()
    dialog.browser_output_port_spin.setValue(8766)
    dialog.browser_output_auto_port_check.setChecked(True)
    assert dialog._save_browser_output_port_settings()
    assert settings.load_output_server_settings(workspace) == {'port': 8766, 'auto_select_port': True}
    assert dialog.browser_output_url_label.text() == 'http://127.0.0.1:8765/output?role=output'
    assert dialog.parent_window.server.url == 'http://127.0.0.1:8765/output'
    dialog._refresh_browser_output_port_controls()
    assert dialog.browser_output_port_spin.value() == 8765
    assert not dialog.browser_output_auto_port_check.isChecked()
    assert dialog.parent_window.server.url == 'http://127.0.0.1:8765/output'
    assert settings.load_output_server_settings(workspace)['port'] == 8766
    assert 'restore_defaults=self._restore_browser_output_defaults' in main
    assert 'dialog._save_browser_output_port_settings()' not in main
    assert 'self._refresh_browser_output_port_controls()' in main.split('def _settings_section_changed(', 1)[1].split('\n    def ', 1)[0]
    page.close()
    dialog.close()
# Cancel is an expected startup result, with no settings writes or Qt loop.
main_tree = ast.parse(main)
cancel_class = next(n for n in main_tree.body if isinstance(n, ast.ClassDef) and n.name == 'OutputServerStartupCancelled')
window_class = next(n for n in main_tree.body if isinstance(n, ast.ClassDef) and n.name == 'MainWindow')
start_method = next(n for n in window_class.body if isinstance(n, ast.FunctionDef) and n.name == '_start_output_server')
run_function = next(n for n in main_tree.body if isinstance(n, ast.FunctionDef) and n.name == 'run')
class CancelInput:
    @staticmethod
    def getInt(*_args):
        return (8765, False)
class ConflictingServer:
    port = 8765
    def start(self):
        raise BindError(8765, 8765, OSError(errno.EADDRINUSE, 'in use'))
cancel_namespace = dict(globals())
cancel_namespace.update(OutputServerBindError=BindError, QInputDialog=CancelInput)
exec(compile(ast.fix_missing_locations(ast.Module(body=[cancel_class, start_method], type_ignores=[])), '<startup cancel>', 'exec'), cancel_namespace)
with tempfile.TemporaryDirectory() as directory:
    workspace = Path(directory)
    instance = SimpleNamespace(server=ConflictingServer(), i18n=Translator(),
                               workspace=SimpleNamespace(paths=SimpleNamespace(root=workspace)))
    try:
        cancel_namespace['_start_output_server'](instance)
    except cancel_namespace['OutputServerStartupCancelled']:
        pass
    else:
        raise AssertionError('Cancel did not stop startup')
    assert not (workspace / 'browser_output.json').exists()

class StartupApp:
    def __init__(self, *_args):
        pass
    def setQuitOnLastWindowClosed(self, *_args):
        pass
    def setApplicationName(self, *_args):
        pass
    def setOrganizationName(self, *_args):
        pass
    def setWindowIcon(self, *_args):
        pass
    def exec(self):
        raise AssertionError('Canceled startup entered the event loop')
def canceled_window(_workspace):
    raise cancel_namespace['OutputServerStartupCancelled']()
import sys
cancel_namespace.update(QApplication=StartupApp, sys=sys,
    __file__=str(ROOT / 'chi_rho_studio/main_window.py'),
    _configure_combo_box_popups=lambda _app: None,
    _open_startup_workspace=lambda _root: object(), MainWindow=canceled_window)
exec(compile(ast.Module(body=[run_function], type_ignores=[]), '<run cancel>', 'exec'), cancel_namespace)
assert cancel_namespace['run']() == 0
print('Output Server port contract tests passed.')
