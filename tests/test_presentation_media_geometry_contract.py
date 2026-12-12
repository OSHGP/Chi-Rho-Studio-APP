from __future__ import annotations
import ast
from pathlib import Path
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]

class Rect:
    def __init__(self, x=0, y=0, width=0, height=0): self.values = (x,y,width,height)
    def x(self): return self.values[0]
    def y(self): return self.values[1]
    def width(self): return self.values[2]
    def height(self): return self.values[3]
    def isEmpty(self): return self.width() <= 0 or self.height() <= 0

source = ast.parse((ROOT / "chi_rho_studio/cef_custom_html.py").read_text())
functions = [node for node in source.body if isinstance(node, ast.FunctionDef)
    and node.name in {"_fit_rect","_scene_frame_rect","_scene_stage_rect","media_target_geometry"}]
namespace = {"QRectF": Rect}
exec(compile(ast.Module(body=functions,type_ignores=[]),"cef geometry","exec"),namespace)
geometry = namespace["media_target_geometry"]

class MediaGeometryTests(unittest.TestCase):
    def test_html_overlay_fills_presentation_only(self):
        snapshot = {"content_type":"announcement","video_mode":"framed","card_size":"large",
                    "presentation_card_size":"fullscreen","video_fit":"cover"}
        full = geometry(snapshot,"presentation",1280,720)
        self.assertEqual((full["x"],full["y"],full["width"],full["height"]),(0,0,1280,720))
        for role in ("preview","output"):
            target = geometry(snapshot,role,1280,720)
            self.assertAlmostEqual(target["width"],1280*.82)
        framed = geometry({**snapshot,"presentation_card_size":"large"},"presentation",1280,720)
        self.assertAlmostEqual(framed["width"],1280*.82)
        self.assertEqual(snapshot["video_mode"],"framed")
        self.assertEqual(snapshot["video_fit"],"cover")

    def test_fullscreen_keeps_existing_host_letterboxing_and_video_fit(self):
        for viewport, expected in (
            ((1920, 1080), (0, 0, 1920, 1080)),
            ((1440, 1080), (0, 135, 1440, 810)),
            ((2560, 1080), (320, 0, 1920, 1080)),
            ((1000, 1000), (0, 218.75, 1000, 562.5)),
        ):
            for saved_ratio in ("16:9", "4:3"):
                with self.subTest(viewport=viewport, saved_ratio=saved_ratio):
                    frame = namespace["_scene_frame_rect"](*viewport)
                    self.assertEqual(frame.values, expected)
                    target = geometry({
                        "content_type": "announcement", "video_mode": "framed",
                        "presentation_card_size": "fullscreen", "video_fit": "contain",
                        "presentation_aspect_ratio": saved_ratio,
                    }, "presentation", *viewport)
                    self.assertEqual(tuple(target[key] for key in ("x", "y", "width", "height")), expected)
        self.assertIsNone(geometry({"content_type":"bible","presentation_card_size":"fullscreen"},"presentation",1280,720))

    def test_native_video_fullscreen_decision_matches_roles(self):
        native = ast.parse((ROOT / "chi_rho_studio/native_video.py").read_text())
        cls = next(node for node in native.body if isinstance(node,ast.ClassDef) and node.name=="NativeVideoOutput")
        sync = next(node for node in cls.body if isinstance(node,ast.FunctionDef) and node.name=="sync_now")
        call = next(node for node in ast.walk(sync) if isinstance(node,ast.Call)
            and isinstance(node.func,ast.Attribute) and node.func.attr=="set_fullscreen_media")
        decision = compile(ast.Expression(call.args[0]),"native video fullscreen","eval")
        for role in ("presentation","preview"):
            for size in ("large","fullscreen"):
                for mode in ("framed","fullscreen"):
                    result = eval(decision,{"self":types.SimpleNamespace(role=role),
                        "snapshot":{"video_mode":mode,"presentation_card_size":size}})
                    self.assertEqual(result,mode=="fullscreen" or (role=="presentation" and size=="fullscreen"))

if __name__=="__main__": unittest.main()
