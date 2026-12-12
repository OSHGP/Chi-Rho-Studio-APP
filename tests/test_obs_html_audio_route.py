"""Exercise production serving methods over HTTP without initializing Qt."""
import ast
import mimetypes
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse,parse_qs,unquote
import tempfile
import threading
import unittest
import urllib.request
import urllib.error

ROOT=Path(__file__).resolve().parents[1]
source=ROOT/'chi_rho_studio/server.py'
tree=ast.parse(source.read_text())
methods=[n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name in ('_serve_obs_audio_asset','_serve_file','do_GET')]
cls=ast.ClassDef(name='Handler',bases=[ast.Name(id='BaseHTTPRequestHandler',ctx=ast.Load())],keywords=[],body=methods,decorator_list=[])
namespace={'BaseHTTPRequestHandler':BaseHTTPRequestHandler,'Path':Path,'HTTPStatus':HTTPStatus,'mimetypes':mimetypes,'re':re,'urlparse':urlparse,'parse_qs':parse_qs,'unquote':unquote}
exec(compile(ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[])),str(source),'exec'),namespace)
Handler=namespace['Handler'];Handler.log_message=lambda *args:None

class RouteTests(unittest.TestCase):
    def test_bridge_html_resources_and_boundaries(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder=Path(temporary);assets=folder/'media';package=assets/'items/test';package.mkdir(parents=True)
            original=b'<!doctype html><html><head><title>Test</title></head><body><audio src="sound.mp3"></audio></body></html>'
            (package/'index.html').write_bytes(original);(package/'sound.mp3').write_bytes(b'0123456789')
            (folder/'secret.html').write_text('outside')
            (package/'escape.html').symlink_to(folder/'secret.html')
            (package/'bad.html').write_bytes(b'\xff\xfe\x00')
            server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
            server.user_assets_root=assets;server.root=ROOT/'templates/standard_renderer'
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            url=f'http://127.0.0.1:{server.server_port}'
            try:
                with urllib.request.urlopen(url+'/obs-html-audio/items/test/index.html') as response:
                    html=response.read().decode()
                    self.assertIn('<script src="/api/obs-html-audio-bridge.js"></script>',html)
                    self.assertLess(html.index('<script'),html.index('<title'))
                self.assertEqual((package/'index.html').read_bytes(),original,'No disk/Bake/checksum changes')
                with urllib.request.urlopen(url+'/user-assets/items/test/index.html') as response:self.assertEqual(response.read(),original)
                with urllib.request.urlopen(url+'/api/obs-html-audio-bridge.js') as response:self.assertIn(b'event.source !== window.parent',response.read())
                request=urllib.request.Request(url+'/obs-html-audio/items/test/sound.mp3',headers={'Range':'bytes=2-5'})
                with urllib.request.urlopen(request) as response:self.assertEqual(response.status,206);self.assertEqual(response.read(),b'2345')
                for suffix,status in [('items/test/escape.html',403),('../secret.html',400),('items/test/bad.html',415)]:
                    with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(url+'/obs-html-audio/'+suffix)
                    try:
                        self.assertEqual(error.exception.code,status)
                    finally:
                        error.exception.close()
            finally:
                server.shutdown();server.server_close();thread.join()

if __name__=='__main__':unittest.main()
