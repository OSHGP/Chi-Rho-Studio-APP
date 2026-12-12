"""Qt-free worker lifecycle checks plus optional real-Qt result application."""
import ast
import copy
import importlib.util
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('crs_settings_bake_status', ROOT / 'chi_rho_studio/settings_bake_status.py')
worker_module = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = worker_module
SPEC.loader.exec_module(worker_module)
Request = worker_module.BakeStatusRequest
Worker = worker_module.SettingsBakeStatusWorker


def request(key):
    return Request(key, Path('/workspace'), {'id': key}, None, {})


def wait_result(worker):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        result = worker.take_result()
        if result is not None:
            return result
        time.sleep(.002)
    raise AssertionError('worker result timed out')


class WorkerTests(unittest.TestCase):
    def test_snapshot_does_not_share_mutable_records_or_drafts(self):
        logical = {'id': 'source', 'crs_scene_baked_media_id': 'baked', 'values': [1]}
        baked = {'id': 'baked', 'crs_scene_bake': {'version': 1}}
        context = {'church_identity': {'name': 'before'}}
        library = SimpleNamespace(root=Path('/workspace'), get=lambda key: baked)
        captured = Request.capture('visible', library, logical, **context)
        logical['values'].append(2)
        baked['crs_scene_bake']['version'] = 2
        context['church_identity']['name'] = 'after'
        self.assertEqual(captured.logical['values'], [1])
        self.assertEqual(captured.baked['crs_scene_bake']['version'], 1)
        self.assertEqual(captured.context['church_identity']['name'], 'before')
        adapter = worker_module._SnapshotLibrary(captured)
        adapter.editable_source_for('source')['values'].append(3)
        self.assertEqual(captured.logical['values'], [1])
        self.assertIsNone(adapter.get('wrong'))

    def test_work_runs_off_caller_thread_and_result_is_consumed_once(self):
        caller = threading.get_ident()
        observed = []
        def evaluate(req):
            observed.append(threading.get_ident())
            return 'current'
        worker = Worker(evaluate)
        try:
            generation = worker.submit([request('a')])
            self.assertEqual(wait_result(worker), (generation, [('a', 'current')]))
            self.assertNotEqual(observed, [caller])
            self.assertIsNone(worker.take_result())
        finally:
            worker.close()

    def test_refresh_coalesces_pending_batches_and_discards_running_result(self):
        entered, release = threading.Event(), threading.Event()
        calls = []
        def evaluate(req):
            calls.append(req.visible_id)
            if req.visible_id == 'old':
                entered.set()
                if not release.wait(3):
                    raise AssertionError('test release timed out')
            return 'current'
        worker = Worker(evaluate)
        try:
            worker.submit([request('old'), request('skip-old')])
            self.assertTrue(entered.wait(3))
            worker.submit([request('superseded')])
            newest = worker.submit([request('latest')])
            release.set()
            self.assertEqual(wait_result(worker), (newest, [('latest', 'current')]))
            self.assertEqual(calls, ['old', 'latest'])
        finally:
            release.set()
            worker.close()

    def test_close_returns_without_waiting_and_discards_late_completion(self):
        entered, release = threading.Event(), threading.Event()
        def evaluate(req):
            entered.set()
            release.wait(3)
            return 'current'
        worker = Worker(evaluate)
        try:
            worker.submit([request('a')])
            self.assertTrue(entered.wait(3))
            worker.close()
            self.assertTrue(worker._thread.is_alive())
            self.assertIsNone(worker.submit([request('b')]))
            release.set()
            worker._thread.join(3)
            self.assertFalse(worker._thread.is_alive())
            self.assertIsNone(worker.take_result())
            worker.close()
        finally:
            release.set()
            worker.close()

    def test_invalidate_clears_completed_result(self):
        worker = Worker(lambda req: 'stale')
        try:
            worker.submit([request('a')])
            deadline = time.monotonic() + 3
            with worker._condition:
                # Wait without consuming the completed result.
                while worker._result is None and time.monotonic() < deadline:
                    worker._condition.wait(.002)
                self.assertIsNotNone(worker._result)
            worker.invalidate()
            self.assertIsNone(worker.take_result())
        finally:
            worker.close()

    def test_error_is_not_current_and_does_not_stop_later_checks(self):
        def evaluate(req):
            if req.visible_id == 'broken':
                raise OSError('private filesystem path')
            return 'unbaked'
        worker = Worker(evaluate)
        try:
            gen = worker.submit([request('broken'), request('good')])
            self.assertEqual(wait_result(worker), (gen, [('broken', 'error'), ('good', 'unbaked')]))
        finally:
            worker.close()


class ClassificationTests(unittest.TestCase):
    """Exercise the existing classifier with snapshots; stub signature I/O."""
    def setUp(self):
        tree = ast.parse((ROOT / 'chi_rho_studio/html_scene_publish.py').read_text(encoding='utf-8'))
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'html_scene_bake_status')
        self.contexts = []
        self.signature = {'digest': 'same'}
        def assemble(logical, **context):
            self.contexts.append(context)
            return logical
        scope = {
            'MediaLibrary': object, 'MediaLibraryError': ValueError,
            'HtmlSceneBakeError': RuntimeError, 'HtmlSceneArtifactError': OSError,
            'Path': Path, 'HTML_SCENE_BAKE_STATUS_UNBAKED': 'unbaked',
            'HTML_SCENE_BAKE_STATUS_STALE': 'stale',
            'HTML_SCENE_BAKE_STATUS_CURRENT': 'current',
            'assemble_html_scene_bake': assemble,
            '_managed_html_source_root': lambda library, logical: library.root,
            'build_html_scene_bake_signature': lambda *args, **kw: self.signature,
            'normalize_html_scene_bake': copy.deepcopy,
        }
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'classifier', 'exec'), scope)
        self.classify = scope['html_scene_bake_status']
        self.logical = {'id': 'source', 'kind': 'html', 'crs_scene_manifest': {}, 'crs_scene_baked_media_id': 'baked'}
        self.baked = {'id': 'baked', 'kind': 'html', 'crs_scene_bake': {'digest': 'same'}}

    def evaluate(self):
        req = Request('visible', Path('/workspace'), self.logical, self.baked, {})
        return self.classify(worker_module._SnapshotLibrary(req), 'source',
                             user_assets_dir=Path('/assets'), church_identity={'name': 'draft'})

    def test_current_and_changed_signature(self):
        self.assertEqual(self.evaluate(), 'current')
        self.assertEqual(self.contexts[0]['church_identity'], {'name': 'draft'})
        self.signature = {'digest': 'changed'}
        self.assertEqual(self.evaluate(), 'stale')

    def test_unbaked_and_missing_published_record(self):
        self.baked = None
        self.assertEqual(self.evaluate(), 'stale')
        self.logical.pop('crs_scene_baked_media_id')
        self.assertEqual(self.evaluate(), 'unbaked')


os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication, QTableWidget, QTableWidgetItem
except ImportError:
    QApplication = None


def settings_methods():
    tree = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'SettingsDialog')
    names = {'_apply_settings_bake_results', '_set_settings_media_bake_status'}
    nodes = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    scope = dict(globals(), HTML_SCENE_BAKE_STATUS_CURRENT='current', HTML_SCENE_BAKE_STATUS_STALE='stale', HTML_SCENE_BAKE_STATUS_UNBAKED='unbaked')
    exec(compile(ast.Module(body=nodes, type_ignores=[]), 'settings_methods', 'exec'), scope)
    return {name: scope[name] for name in names}


@unittest.skipIf(QApplication is None, 'PySide6 unavailable')
class QtResultTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.Harness = type('Harness', (), settings_methods())

    def setUp(self):
        self.h = self.Harness()
        self.h.translator = SimpleNamespace(tr=lambda key, fallback: fallback)
        self.h._settings_bake_generation = 2
        self.h._settings_bake_poll = SimpleNamespace(stop=lambda: None)
        self.h.isVisible = lambda: True
        self.h._media_stack_index = 4
        self.h.settings_stack = SimpleNamespace(currentIndex=lambda: 4)
        self.h._settings_media_source_role = lambda: int(Qt.UserRole) + 1
        self.table = QTableWidget(3, 6)
        self.h.settings_media_table = self.table
        for row, (key, source) in enumerate([('b', 'host'), ('a', 'guest'), ('a', 'host')]):
            item = QTableWidgetItem('Checking…')
            item.setData(Qt.UserRole, key)
            item.setData(int(Qt.UserRole) + 1, source)
            self.table.setItem(row, 5, item)

    def tearDown(self):
        self.table.deleteLater()
        self.app.processEvents()

    def deliver(self, generation, statuses):
        self.h._settings_bake_worker = SimpleNamespace(take_result=lambda: (generation, statuses))
        self.h._apply_settings_bake_results()

    def test_results_use_host_ids_not_row_indices_and_preserve_signals(self):
        self.table.blockSignals(True)
        self.deliver(2, [('a', 'current'), ('b', 'stale')])
        self.assertEqual(self.table.item(0, 5).text(), 'Needs Re-Bake')
        self.assertEqual(self.table.item(1, 5).text(), 'Checking…')
        self.assertEqual(self.table.item(2, 5).text(), 'Baked ✓')
        self.assertTrue(self.table.signalsBlocked())

    def test_stale_generation_hidden_dialog_and_other_page_are_ignored(self):
        self.deliver(1, [('a', 'current')])
        self.assertEqual(self.table.item(2, 5).text(), 'Checking…')
        self.h.isVisible = lambda: False
        self.deliver(2, [('a', 'current')])
        self.assertEqual(self.table.item(2, 5).text(), 'Checking…')
        self.h.isVisible = lambda: True
        self.h.settings_stack.currentIndex = lambda: 8
        self.deliver(2, [('a', 'current')])
        self.assertEqual(self.table.item(2, 5).text(), 'Checking…')

    def test_sorting_and_error_label_are_preserved(self):
        self.table.setSortingEnabled(True)
        self.deliver(2, [('a', 'error'), ('b', 'unbaked')])
        self.assertTrue(self.table.isSortingEnabled())
        texts = [self.table.item(row, 5).text() for row in range(3)]
        self.assertCountEqual(texts, ['Check failed', 'Not Baked', 'Checking…'])


if __name__ == '__main__':
    unittest.main()
