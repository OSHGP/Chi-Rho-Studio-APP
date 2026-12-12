from __future__ import annotations
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from chi_rho_studio.component_worker import ComponentWorkers, resolve_worker
from chi_rho_studio.template_manager import TemplateManager


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.home=Path(self.temp.name)
        self.installed=self.home/"installed";self.package=self.installed/"backgrounds/example.clouds"
        self.package.mkdir(parents=True)
        self.manifest={"id":"example.clouds","package_type":"background","worker_script":"worker.js"}
        (self.package/"manifest.json").write_text(json.dumps(self.manifest))
        (self.package/"worker.js").write_text('onmessage = () => postMessage({type:"ready"});')
        self.url="/component-worker/installed/backgrounds/example.clouds/worker.js"
        self.roots={"installed":self.installed,"bundled":self.home/"bundled","guest":None}
        self.clock=100
        self.manager=ComponentWorkers(lambda:self.roots,ROOT/"templates/component_worker",clock=lambda:self.clock)

    def tearDown(self):
        self.manager.close();self.temp.cleanup()

    def acquire(self,client="a"*32,url=None):
        return self.manager.acquire(url or self.url,client,"http://127.0.0.1:8765",8765)

    def test_install_and_reload_route_worker_without_host_assets(self):
        archive=self.home/"package.zip"
        with zipfile.ZipFile(archive,"w") as z:
            for name in ("manifest.json","worker.js"):z.write(self.package/name,name)
        manager=TemplateManager(self.home/"imported",self.home/"bundled")
        installed=manager.install(archive)
        self.assertEqual(installed["worker_script"],"worker.js")
        urls=manager.component_urls("background","example.clouds")
        self.assertEqual(urls["stylesheet_url"],"");self.assertEqual(urls["fragment_url"],"")
        self.assertEqual(urls["script_url"],self.url)

    def test_mixed_page_script_or_card_worker_rejected(self):
        for field,value in (("script","worker.js"),("fragment","fragment.html"),("stylesheet","style.css"),("package_type","card")):
            manifest={**self.manifest,field:value}
            with self.subTest(field=field),self.assertRaises(ValueError):
                TemplateManager._validate_manifest(manifest,self.package,manifest["package_type"])

    def test_paths_and_non_declared_scripts_rejected(self):
        (self.package/"other.js").write_text("// unrelated")
        for url in (self.url.replace("worker.js","other.js"),self.url.replace("worker.js","../worker.js"),
                    self.url.replace("backgrounds","cards"),self.url+"?outside=1","https://example.invalid/worker.js"):
            with self.subTest(url=url),self.assertRaises(ValueError):resolve_worker(self.roots,url)

    def test_symlink_escape_rejected(self):
        outside=self.home/"outside.js";outside.write_text("// private")
        (self.package/"worker.js").unlink();(self.package/"worker.js").symlink_to(outside)
        with self.assertRaises(ValueError):resolve_worker(self.roots,self.url)

    def test_origin_has_only_bootstrap_and_worker_and_denies_network(self):
        origin=self.acquire()["origin"]
        with urllib.request.urlopen(origin+"/worker.js") as response:
            csp=response.headers["Content-Security-Policy"]
            for directive in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(directive,csp)
        with urllib.request.urlopen(origin+"/") as response:
            self.assertIn("autoplay=()",response.headers["Permissions-Policy"])
        for path in ("/api/state","/api/announcement-control","/manifest.json","/../worker.js"):
            with self.subTest(path=path),self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(origin+path)
            self.assertEqual(error.exception.code,404)
            error.exception.close()

    def test_shared_lease_release_keeps_other_output_and_expiry_cleans_up(self):
        first=self.acquire();second=self.acquire("b"*32)
        self.assertEqual(first["origin"],second["origin"])
        self.assertEqual(first["timeline"]["phase"],second["timeline"]["phase"])
        self.manager.release("a"*32);self.assertEqual(len(self.manager.sessions),1)
        self.clock+=16;self.manager.sweep();self.assertFalse(self.manager.sessions)

    def test_other_package_and_changed_script_get_separate_origins(self):
        first=self.acquire()
        other=self.installed/"backgrounds/example.other";shutil.copytree(self.package,other)
        manifest={**self.manifest,"id":"example.other"};(other/"manifest.json").write_text(json.dumps(manifest))
        second=self.acquire("b"*32,self.url.replace("example.clouds","example.other"))
        self.assertNotEqual(first["origin"],second["origin"])
        (self.package/"worker.js").write_text("// updated drawing")
        updated=self.acquire()
        self.assertNotEqual(first["origin"],updated["origin"])
        self.assertEqual(len(self.manager.sessions),2)

    def test_guest_unmount_and_nonlocal_origin_fail(self):
        self.roots["guest"]=self.installed
        self.acquire(url=self.url.replace("installed","guest"))
        self.roots["guest"]=None
        with self.assertRaises(ValueError):self.acquire(url=self.url.replace("installed","guest"))
        with self.assertRaises(ValueError):self.manager.acquire(self.url,"b"*32,"http://192.0.2.1:8765",8765)

    def test_timeline_survives_new_layers_pause_and_settings_changes(self):
        def sample(client="a"*32,channel="output",**motion):
            return self.manager.acquire(self.url,client,"http://127.0.0.1:8765",8765,
                                        channel=channel,motion=motion)["timeline"]
        sample(animate=True,speed=15,rotation=.5)
        self.clock+=10
        next_layer=sample("b"*32,animate=True,speed=15,rotation=.5)
        self.assertAlmostEqual(next_layer["phase"],10/(53.5*4))
        self.assertAlmostEqual(next_layer["spin"],10*.5*.045)
        self.assertAlmostEqual(next_layer["css_time_ms"],10*1000*48/53.5)
        same=sample(animate=False,speed=15,rotation=.5)
        self.clock+=30
        paused=sample("c"*32,animate=False,speed=15,rotation=.5)
        self.assertEqual(paused["phase"],same["phase"])
        self.assertEqual(paused["spin"],same["spin"])
        self.assertEqual(paused["css_time_ms"],same["css_time_ms"])
        self.assertEqual(paused["css_rate"],0)
        resumed=sample(animate=True,speed=100,rotation=1)
        self.assertEqual(resumed["phase"],same["phase"])
        self.assertAlmostEqual(resumed["phase_rate"],1/44)
        self.assertEqual(resumed["css_time_ms"],same["css_time_ms"])
        self.assertAlmostEqual(resumed["css_rate"],48/11)
        independent=sample("d"*32,channel="presentation",animate=True)
        self.assertEqual(independent["phase"],0)
        self.assertEqual(independent["css_time_ms"],0)
        self.manager.release("a"*32);self.manager.release("b"*32);self.manager.release("c"*32)
        self.clock+=2
        restarted=sample(animate=True,speed=100,rotation=1)
        self.assertAlmostEqual(restarted["phase"],(same["phase"]+2/44)%1)
        self.assertAlmostEqual(restarted["css_time_ms"],same["css_time_ms"]+2000*48/11)


if __name__=="__main__":unittest.main()
