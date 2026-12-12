"""Exercise production host methods with explicit clock/session boundaries."""
import ast
import json
from pathlib import Path
import threading
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]


def methods(path, class_name, names, namespace):
    tree = ast.parse((ROOT / path).read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name)
    selected = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(selected) == len(names)
    exec(compile(ast.fix_missing_locations(ast.Module(body=selected, type_ignores=[])), str(path), 'exec'), namespace)
    return namespace


class RelayTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.clock = types.SimpleNamespace(monotonic=lambda:self.now, time=lambda:1000+self.now)
        self.commands = []; self.samples = []
        self.manager = types.SimpleNamespace(_live_source='/user-assets/items/a/index.html',
            _custom_visible=True, _live_content_revision=7, _media_request_serial=0,
            _media_request=None, session=types.SimpleNamespace(send_command=self.commands.append),
            output_server=types.SimpleNamespace(set_custom_html_audio_state=lambda **kw:self.samples.append(kw)))
        self.ns = methods('chi_rho_studio/cef_custom_html.py', 'CefCustomHtmlManager',
            {'_request_media_state', '_receive_media_state'}, {'time':self.clock})

    def request(self):
        self.ns['_request_media_state'](self.manager)
        return self.manager._media_request_serial

    def receive(self, request):
        self.ns['_receive_media_state'](self.manager, {'request':request,'media':[]})

    def test_current_sample_forwarded_and_backpressure_bounded(self):
        request=self.request(); self.request()
        self.assertEqual(len(self.commands),1)
        self.now += .02; self.receive(request)
        self.assertEqual(len(self.samples),1)
        self.assertEqual(self.samples[0]['revision'],7)
        self.assertAlmostEqual(self.samples[0]['sampled_at'],1100.01)
        self.request(); self.assertEqual(len(self.commands),2)

    def test_queue_take_hidden_and_late_reply_are_rejected(self):
        for attr, value in [('_live_content_revision',8), ('_live_source','/user-assets/b'),
                            ('_custom_visible',False)]:
            with self.subTest(attr=attr):
                self.setUp(); request=self.request(); setattr(self.manager,attr,value)
                self.receive(request); self.assertEqual(self.samples,[])
        self.setUp(); request=self.request(); self.now+=2
        self.receive(request); self.assertEqual(self.samples,[])

    def test_wrong_reply_does_not_consume_pending_request(self):
        request=self.request(); self.receive(request+1)
        self.assertIsNotNone(self.manager._media_request)
        self.receive(request); self.assertEqual(len(self.samples),1)

    def test_endpoint_rejects_old_source_revision_and_expired_sample(self):
        ns=methods('chi_rho_studio/server.py','SceneRequestHandler',{'_serve_custom_html_audio_state'}, {'time':self.clock})
        sample=dict(source='/user-assets/a',revision=7,media=[],sampled_at=1100,received_at=100)
        state=dict(html_url='/user-assets/a',content_revision=7)
        server=types.SimpleNamespace(custom_html_audio_state=sample,custom_html_lock=threading.RLock(),
            custom_html_ready=True,custom_html_source='/user-assets/a',state=types.SimpleNamespace(snapshot=lambda:state))
        captured=[]; handler=types.SimpleNamespace(server=server,_json=captured.append)
        def call():
            ns['_serve_custom_html_audio_state'](handler)
            return captured[-1]
        self.assertTrue(call()['available']); self.assertNotIn('received_at',call())
        state['content_revision']=8; self.assertFalse(call()['available'])
        state['content_revision']=7; state['html_url']='/user-assets/b'
        self.assertFalse(call()['available'])
        state['html_url']='/user-assets/a'; self.now+=2
        self.assertFalse(call()['available'])


if __name__ == '__main__':
    unittest.main()
