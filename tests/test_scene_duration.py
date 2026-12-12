"""Exercise the production feedback boundary and display formatting."""
import ast
import importlib.util
import json
import math
from pathlib import Path
from types import SimpleNamespace
import threading
import unittest
from urllib.parse import unquote, urlparse
from http import HTTPStatus

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('scene_duration', ROOT / 'chi_rho_studio/scene_duration.py')
duration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(duration)


def method(path, owner, name, namespace):
    tree = ast.parse((ROOT / path).read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == owner)
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), 'exec'), namespace)
    return namespace[name]


class Translator:
    def tr(self, key, fallback):
        return fallback


class DurationTests(unittest.TestCase):
    def report(self, **changes):
        return dict(revision=3, sequence=1, kind='finite', seconds=30, **changes)

    def test_labels_round_up_and_distinguish_loop_static_and_open(self):
        for kind, seconds, expected in [('finite', 30.1, 'Estimate: ~00:31'),
                ('cycle', 3601, 'Cycle: ~1:00:01'), ('open', 0, 'No fixed end'),
                ('static', 0, 'Static')]:
            report = {'revision':3, 'sequence':1, 'kind':kind, 'seconds':seconds}
            self.assertEqual(duration.duration_label(report, Translator()), expected)
        self.assertEqual(duration.duration_label({}, Translator()), '')

    def test_boundary_rejects_nonfinite_bool_out_of_range_and_invalid_status(self):
        for field, values in {'seconds': [True, -1, math.nan, math.inf, 86401, '30'],
                              'revision':[True, -1, 1.5], 'sequence':[0, False],
                              'kind':['<b>30</b>', [], 'unknown']}.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    duration.normalize_duration_feedback({**self.report(), field:value})
        with self.assertRaises(ValueError):
            duration.normalize_duration_feedback({**self.report(), 'kind':'open'})

    def test_http_boundary_scopes_token_revision_and_sequence_without_live_mutation(self):
        namespace = dict(unquote=unquote, urlparse=urlparse, json=json,
                         HTTPStatus=HTTPStatus, normalize_duration_feedback=duration.normalize_duration_feedback)
        tree=ast.parse((ROOT/'chi_rho_studio/server.py').read_text())
        owner=next(n.name for n in tree.body if isinstance(n,ast.ClassDef)
                   and any(isinstance(f,ast.FunctionDef) and f.name=='do_POST' for f in n.body))
        post=method('chi_rho_studio/server.py', owner, 'do_POST', namespace)
        state={'revision':3, 'settings_preview_duration_estimate':True}
        server=SimpleNamespace(settings_preview_states={'secret':state},
            settings_preview_duration_feedbacks={}, settings_preview_lock=threading.RLock())
        response=[]
        handler=SimpleNamespace(path='/api/settings-preview-duration', server=server,
            _json=lambda data, status=200: response.append((data,status)))
        def send(**changes):
            handler._read_json=lambda: dict(token='secret', **self.report()) | changes
            post(handler)
            return response[-1]
        self.assertTrue(send()[0]['current'])
        self.assertFalse(send(sequence=1, seconds=99)[0]['current'])
        self.assertFalse(send(revision=2,sequence=2)[0]['current'])
        self.assertTrue(send(sequence=3,seconds=42)[0]['current'])
        self.assertEqual(server.settings_preview_duration_feedbacks['secret']['seconds'],42)
        self.assertEqual(send(token='wrong')[1],400)
        self.assertEqual(send(seconds=True)[1],400)
        state['settings_preview_duration_estimate']=False
        self.assertFalse(send(sequence=4)[0]['current'])
        self.assertEqual(state,{'revision':3,'settings_preview_duration_estimate':False})

    def test_channel_change_and_close_discard_measurements(self):
        namespace=dict(copy=__import__('copy'))
        set_state=method('chi_rho_studio/server.py','OutputServer','set_settings_preview_state',namespace)
        close=method('chi_rho_studio/server.py','OutputServer','close_settings_preview_channel',namespace)
        httpd=SimpleNamespace(settings_preview_states={'secret':{}},settings_preview_ready_revisions={'secret':1},
            settings_preview_card_size_feedbacks={'secret':{}},settings_preview_typography_feedbacks={'secret':{}},
            settings_preview_duration_feedbacks={'secret':self.report()},settings_preview_lock=threading.RLock())
        host=SimpleNamespace(httpd=httpd)
        self.assertTrue(set_state(host,'secret',{'revision':4}))
        self.assertEqual(httpd.settings_preview_duration_feedbacks,{})
        httpd.settings_preview_duration_feedbacks['secret']=self.report()
        close(host,'secret')
        self.assertEqual(httpd.settings_preview_duration_feedbacks,{})
        self.assertEqual(httpd.settings_preview_states,{})



class ManifestDurationTests(unittest.TestCase):
    def test_capability_is_optional_boolean_and_survives_normalization(self):
        import sys
        import tempfile
        sys.path.insert(0, str(ROOT))
        from chi_rho_studio.html_scene_manifest import load_html_scene_manifest, HtmlSceneManifestError
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'index.html').write_text('<html></html>')
            base={'schema':'chi-rho-studio.scene','version':1,'uses':[],'controls':[]}
            for value in (None,False,True,'true',1,{}):
                raw=dict(base)
                if value is not None:raw['duration_estimate']=value
                (root/'crs-scene.json').write_text(json.dumps(raw))
                if value is None:
                    self.assertNotIn('duration_estimate',load_html_scene_manifest(root))
                elif isinstance(value,bool):
                    self.assertIs(load_html_scene_manifest(root)['duration_estimate'],value)
                else:
                    with self.assertRaises(HtmlSceneManifestError): load_html_scene_manifest(root)



class DetailsDurationTests(unittest.TestCase):
    def test_enlarged_panel_is_authoritative_and_docked_snapshot_can_be_restored(self):
        namespace={'duration_label':duration.duration_label}
        receive=method('chi_rho_studio/main_window.py','MediaDetailsDialog','_refresh_scene_duration',namespace)
        values=[];dock=object();enlarged=object()
        owner=SimpleNamespace(live_preview_panel=dock,_detached_preview_panel=enlarged,
            scene_duration_label=SimpleNamespace(setText=values.append),translator=Translator())
        report={'revision':1,'sequence':1,'kind':'finite','seconds':20}
        receive(owner,report,dock);self.assertEqual(values,[])
        receive(owner,report,enlarged);self.assertEqual(values[-1],'Estimate: ~00:20')
        owner._detached_preview_panel=None
        receive(owner,report);self.assertEqual(values[-1],'Estimate: ~00:20')
        receive(owner,{},dock);self.assertEqual(values[-1],'')


if __name__=='__main__': unittest.main()
