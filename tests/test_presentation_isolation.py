"""Transport, lifecycle and optional real Qt child-process isolation checks.

The Qt checks use generated framebuffer/video fixtures, not a real CEF browser
or physical output device. They do not replace the manual output checks.
"""
import base64
import copy
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest

from chi_rho_studio.audio_ingress import AudioIngress, BUDGET
from chi_rho_studio.presentation_link import (
    Decoder, MAX_PACKET, PresentationBridge, PresentationClient, encode, video_key,
)
from chi_rho_studio.presentation_snapshot import project_presentation_state


class State:
    def __init__(self, **values):
        self.lock = threading.Lock()
        self.value = dict(content_type="announcement", media_kind="video",
            video_url="/user-assets/test.mp4", content_revision=1,
            announcement_playback_revision=1, announcement_playback_state="playing",
            announcement_playback_updated_at=time.time(), announcement_playback_position=0.,
            announcement_duration=10., video_output_volume=25, video_muted=False)
        self.value.update(values)

    def snapshot(self):
        with self.lock:
            return copy.deepcopy(self.value)

    def update(self, **values):
        with self.lock:
            self.value.update(values)

    def report_announcement_metadata(self, revision, duration):
        with self.lock:
            if revision != self.value["announcement_playback_revision"]:
                return False
            self.value["announcement_duration"] = duration
            return True

    def mark_announcement_ended(self, revision, position):
        with self.lock:
            if revision != self.value["announcement_playback_revision"] or self.value.get("video_loop"):
                return False
            self.value.update(announcement_playback_state="ended", announcement_playback_position=position,
                announcement_playback_revision=revision + 1, announcement_playback_updated_at=time.time())
            return True


def wait_until(predicate, timeout=3, pump=None):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pump:
            pump()
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


class ProtocolTests(unittest.TestCase):
    def test_snapshot_excludes_large_rendered_text_without_changing_timing(self):
        snapshot = State().snapshot()
        snapshot["verses"] = ["long passage"] * 100000
        projected = project_presentation_state(snapshot)
        self.assertNotIn("verses", projected)
        for key in ("announcement_playback_updated_at", "announcement_playback_position",
                    "announcement_playback_revision", "content_revision", "video_url"):
            self.assertEqual(projected[key], snapshot[key])
        self.assertLess(len(encode(projected)), 2048)

    def test_fragmented_and_coalesced_packets(self):
        messages = [{"kind": "state", "text": "שלום"}, {"kind": "status", "ack": 3}]
        wire = b"".join(map(encode, messages))
        decoder = Decoder()
        result = []
        for byte in wire:
            result += decoder.feed(bytes([byte]))
        self.assertEqual(result, messages)
        self.assertEqual(Decoder().feed(wire), messages)

    def test_size_and_shape_rejected(self):
        for size in [0, MAX_PACKET + 1]:
            with self.assertRaises(ValueError):
                Decoder().feed(struct.pack("!I", size))
        with self.assertRaises(ValueError):
            Decoder().feed(struct.pack("!I", 2) + b"[]")
        with self.assertRaises(ValueError):
            encode({"data": "x" * MAX_PACKET})

    def test_pcm_rejects_old_take_seek_pause_and_generation(self):
        state, ingress = State(), AudioIngress()
        bridge = PresentationBridge(state, ingress)
        self.addCleanup(bridge.close)
        ingress.select("video", (1, "", "/user-assets/test.mp4"))
        message = dict(kind="pcm", key=video_key(state.snapshot()), epoch=2,
                       data=base64.b64encode(b"\0" * 80).decode())
        bridge._receive(message)
        self.assertEqual(len(ingress.take()[1]), 1)
        bridge._receive(dict(message, epoch=1))
        self.assertFalse(ingress.take()[1])
        state.update(announcement_playback_revision=2)
        bridge._receive(message)
        self.assertFalse(ingress.take()[1])
        message["key"] = video_key(state.snapshot())
        state.update(announcement_playback_state="paused")
        bridge._receive(message)
        self.assertFalse(ingress.take()[1])
        state.update(announcement_playback_state="playing", content_revision=2)
        bridge._receive(message)
        self.assertFalse(ingress.take()[1])

    def test_pcm_cannot_flush_or_feed_html_owner(self):
        state, ingress = State(), AudioIngress()
        bridge = PresentationBridge(state, ingress)
        self.addCleanup(bridge.close)
        ingress.select("html", "html-document")
        epoch = ingress.config()[0]
        bridge._receive(dict(kind="flush", key=video_key(state.snapshot()), epoch=100))
        self.assertEqual(ingress.config()[0], epoch)
        self.assertEqual(ingress.config()[1], "html")

    def test_eof_reports_are_revision_guarded_and_deduplicated(self):
        state = State()
        bridge = PresentationBridge(state, AudioIngress())
        self.addCleanup(bridge.close)
        old = video_key(state.snapshot())
        state.update(announcement_playback_revision=2)
        bridge._receive(dict(kind="status", ended=dict(key=old, position=10)))
        self.assertEqual(state.snapshot()["announcement_playback_state"], "playing")
        report = dict(kind="status", ended=dict(key=video_key(state.snapshot()), position=10))
        bridge._receive(report)
        bridge._receive(report)
        self.assertEqual(state.snapshot()["announcement_playback_state"], "ended")
        self.assertEqual(state.snapshot()["announcement_playback_revision"], 3)

    def test_pcm_budget_and_sender_backlog_are_bounded(self):
        client = PresentationClient(1, "x" * 64)
        client.ingress.select("video", [1, 1, "v"])
        for _ in range(40):
            client.ingress.submit("video", b"\0" * 8000)
        self.assertLessEqual(client.ingress.bytes, BUDGET)
        self.assertTrue(any(chunk[2] for chunk in client.ingress.take()[1]))


class ThreadLinkTests(unittest.TestCase):
    def setUp(self):
        self.state, self.ingress = State(), AudioIngress()
        self.ingress.select("video", (1, "", "/user-assets/test.mp4"))
        self.bridge = PresentationBridge(self.state, self.ingress, lambda: 1)
        self.bridge.publish({"scene_path": "fixture"})
        self.bridge.start()
        self.client = PresentationClient(self.bridge.port, self.bridge.token)
        self.client.start()
        self.assertTrue(self.bridge.connected.wait(2))

    def tearDown(self):
        self.client.close()
        self.bridge.close()
        self.client.thread.join(2)
        self.bridge.thread.join(2)
        self.assertFalse(self.client.thread.is_alive())
        self.assertFalse(self.bridge.thread.is_alive())

    def test_state_and_pcm_flow_without_gui_callbacks(self):
        self.assertTrue(wait_until(lambda: self.client.latest is not None))
        message, _ = self.client.take()
        self.assertEqual(message["ready"], 1)
        self.client.ingress.select("video", video_key(self.state.snapshot()))
        self.client.ingress.submit("video", b"\0" * 800)
        self.assertTrue(wait_until(lambda: self.ingress.bytes > 0))
        self.assertEqual(self.ingress.config()[3], 0.25)
        self.state.update(video_muted=True, announcement_playback_revision=2)
        self.assertTrue(wait_until(lambda: self.ingress.config()[3] == 0))
        self.assertTrue(wait_until(lambda: self.client.latest is not None
            and self.client.latest["state"]["announcement_playback_revision"] == 2))

    def test_child_status_does_not_flood_the_connection(self):
        count = 0
        original_receive = self.bridge._receive

        def observe(message):
            nonlocal count
            if message.get("kind") == "status":
                count += 1
            original_receive(message)

        self.bridge._receive = observe
        time.sleep(0.35)
        self.assertFalse(self.client.stopped.is_set())
        self.assertFalse(self.bridge.stopped.is_set())
        self.assertGreaterEqual(count, 3)
        self.assertLessEqual(count, 35)

    def test_child_keeps_receiving_while_parent_pauses_pcm_drain(self):
        entered = threading.Event()
        release = threading.Event()
        original_receive = self.bridge._receive

        def pause_once(message):
            if message.get("kind") == "status" and not entered.is_set():
                entered.set()
                release.wait(2.4)
            original_receive(message)

        self.bridge._receive = pause_once
        self.assertTrue(entered.wait(2))
        self.client.ingress.select("video", video_key(self.state.snapshot()))
        try:
            end = time.monotonic() + 2.25
            while time.monotonic() < end:
                self.client.ingress.submit("video", b"\0" * BUDGET)
                time.sleep(0.01)
            self.assertFalse(self.client.stopped.is_set())
        finally:
            release.set()
        self.client.set_status(probe="resumed")
        self.assertTrue(wait_until(
            lambda: self.bridge.read_status().get("probe") == "resumed", 2
        ))
        self.assertFalse(self.bridge.stopped.is_set())

    def test_link_recovers_after_vm_scheduling_gap(self):
        entered = threading.Event()
        release = threading.Event()
        original_receive = self.bridge._receive

        def pause_once(message):
            if message.get("kind") == "status" and not entered.is_set():
                entered.set()
                release.wait(6)
            original_receive(message)

        self.bridge._receive = pause_once
        self.assertTrue(entered.wait(2))
        try:
            time.sleep(5.5)
            self.assertFalse(self.client.stopped.is_set())
            self.assertFalse(self.bridge.stopped.is_set())
        finally:
            release.set()
        self.client.set_status(probe="after-gap")
        self.assertTrue(wait_until(
            lambda: self.bridge.read_status().get("probe") == "after-gap", 2
        ))
        self.assertFalse(self.client.stopped.is_set())

    def test_commands_acknowledge_after_child_consumption(self):
        serial = self.bridge.command("release_assets", root="fixture")
        self.assertFalse(self.bridge.wait_ack(serial, 0.02))
        self.assertTrue(wait_until(lambda: bool(self.client.commands)))
        _, commands = self.client.take()
        self.assertEqual(commands[0]["serial"], serial)
        self.client.set_status(ack=serial)
        self.assertTrue(self.bridge.wait_ack(serial, 2))

    def test_parent_disconnect_stops_child_worker(self):
        self.bridge.close()
        self.assertTrue(self.client.stopped.wait(2))

    def test_child_disconnect_flushes_pending_video_audio(self):
        self.ingress.submit("video", b"\0" * 80)
        self.client.close()
        self.assertTrue(self.bridge.stopped.wait(2))
        self.assertFalse(self.ingress.take()[1])

    def test_child_disconnect_silences_canonical_html_without_parent_gui(self):
        self.ingress.select("html", "document")
        self.ingress.submit("html", b"\0" * 80)
        self.client.close()
        self.assertTrue(self.bridge.stopped.wait(2))
        self.assertIsNone(self.ingress.config()[1])
        self.assertFalse(self.ingress.submit("html", b"\0" * 80))

    def test_control_backlog_is_bounded(self):
        # Stop network consumption, then fill the locked control queue.
        self.bridge.close()
        self.bridge.thread.join(2)
        for _ in range(32):
            self.bridge.command("activate")
        with self.assertRaises(RuntimeError):
            self.bridge.command("activate")


class AuthenticationTests(unittest.TestCase):
    def test_wrong_token_does_not_claim_listener(self):
        bridge = PresentationBridge(State(), AudioIngress())
        bridge.start()
        try:
            bad = socket.create_connection(("127.0.0.1", bridge.port), timeout=1)
            bad.sendall(b"x" * 64)
            self.assertEqual(bad.recv(1), b"")
            bad.close()
            self.assertFalse(bridge.connected.is_set())
            client = PresentationClient(bridge.port, bridge.token)
            client.start()
            try:
                self.assertTrue(bridge.connected.wait(2))
            finally:
                client.close()
                client.thread.join(2)
        finally:
            bridge.close()
            bridge.thread.join(2)


try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QAction
    from chi_rho_studio.presentation_controller import PresentationController
    from chi_rho_studio.cef_custom_html import CefCustomHtmlManager
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class QtPolicyTests(unittest.TestCase):
    def test_external_window_owns_audio_only_while_connected(self):
        ingress = AudioIngress()
        session = SimpleNamespace(set_audio_muted=lambda value: None,
                                  set_audio_volume=lambda value: None)
        owner = SimpleNamespace(audio_active=True)
        manager = SimpleNamespace(_external_presentations=[owner], _hosts=[], _scene_sessions={},
            preview_scene_session=session, presentation_scene_session=session, session=session,
            _live_source="", _custom_visible=False, view_memory=SimpleNamespace(hold_frames=False),
            _presentation_audio_policy=CefCustomHtmlManager._presentation_audio_policy,
            _html_source=CefCustomHtmlManager._html_source, _video_state=CefCustomHtmlManager._video_state,
            presentation_audio=SimpleNamespace(select=ingress.select, set_gain=ingress.set_gain))
        snapshot = State(content_type="bible", media_kind="", video_url="").snapshot()
        CefCustomHtmlManager._sync_presentation_audio_policy(manager, snapshot)
        self.assertEqual(ingress.config()[1], "scene")
        snapshot.update(content_type="announcement", media_kind="html", html_url="fixture",
                        html_audio_allowed=True)
        manager._live_source, manager._custom_visible = "fixture", True
        CefCustomHtmlManager._sync_presentation_audio_policy(manager, snapshot)
        self.assertEqual(ingress.config()[1], "html")
        owner.audio_active = False
        CefCustomHtmlManager._sync_presentation_audio_policy(manager, snapshot)
        self.assertIsNone(ingress.config()[1])


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class QtChildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / ".cef_runtime").mkdir()
        self.frame = self.root / "frame.bin"
        self.writer_stop = threading.Event()
        # Same version-2 framebuffer format as the CEF helper. Animate it from
        # a thread so the parent GUI can be completely unserviced in the test.
        self.frame.write_bytes(b"\0" * (64 + 16 * 16 * 4))
        def write_frames():
            import mmap
            header = struct.Struct("<6I2Q24s")
            with self.frame.open("r+b") as file:
                with mmap.mmap(file.fileno(), 0) as mm:
                    sequence = 0
                    while not self.writer_stop.wait(0.015):
                        sequence += 2
                        mm[:64] = header.pack(0x46535243, 2, 16, 16, 64, 1, sequence - 1, 0, b"")
                        mm[64:] = bytes([sequence % 255, 20, 40, 255]) * 256
                        mm[:64] = header.pack(0x46535243, 2, 16, 16, 64, 1, sequence, 0, b"")
        self.writer = threading.Thread(target=write_frames)
        self.writer.start()
        self.state = State(content_type="bible", media_kind="", video_url="")
        self.ingress = AudioIngress()
        self.owners = set()
        self.manager = SimpleNamespace(workspace_root=self.root,
            output_server=SimpleNamespace(local_render_ready_revision=lambda role: self.state.snapshot()["content_revision"]),
            presentation_audio=SimpleNamespace(ingress=self.ingress),
            presentation_descriptor=lambda: dict(scene_path=str(self.frame), custom_path="",
                custom_source="", custom_revision=-1, custom_ready=False),
            attach_external_presentation=self.attach,
            detach_external_presentation=self.owners.discard,
            sync_presentation_audio_policy=lambda: None)
        self.action = QAction()
        self.action.setShortcut("F11")
        self.controllers = []

    def attach(self, owner):
        self.owners.add(owner)
        snap = self.state.snapshot()
        if snap["media_kind"] == "video":
            self.ingress.select("video", (snap["content_revision"], "", snap["video_url"]))

    def open(self):
        controller = PresentationController(SimpleNamespace(tr=lambda key, fallback: fallback),
            self.state, self.root, self.manager, self.action)
        self.controllers.append(controller)
        controller.show()
        self.assertTrue(wait_until(lambda: controller.bridge.read_status().get("ready"), 8,
                                  self.app.processEvents), controller.bridge.error)
        return controller

    def tearDown(self):
        for controller in self.controllers:
            if not controller._closed:
                self.assertTrue(controller.shutdown())
            controller.bridge.thread.join(2)
        self.writer_stop.set()
        self.writer.join(2)
        self.app.processEvents()
        self.temp.cleanup()

    def test_frames_continue_while_parent_gui_is_blocked_then_reopen(self):
        controller = self.open()
        before = controller.bridge.read_status()["scene_frames"]
        time.sleep(0.4)  # Deliberately do not process parent Qt events.
        after = controller.bridge.read_status()["scene_frames"]
        self.assertGreater(after - before, 8)
        self.assertTrue(controller.shutdown())
        self.assertFalse(self.owners)
        reopened = self.open()
        self.assertTrue(reopened.bridge.read_status()["ready"])

    def test_fullscreen_and_asset_ack_do_not_need_parent_gui_pumping(self):
        controller = self.open()
        controller.toggle_fullscreen()
        self.assertTrue(wait_until(lambda: controller.bridge.read_status().get("fullscreen")))
        controller.toggle_fullscreen()
        self.assertTrue(wait_until(lambda: not controller.bridge.read_status().get("fullscreen")))
        self.assertTrue(controller.release_assets(self.root / "unused-guest"))

    def test_custom_framebuffer_continues_without_parent_frame_forwarding(self):
        self.state.update(content_type="announcement", media_kind="html",
                          html_url="/user-assets/html/items/fixture/index.html")
        self.manager.presentation_descriptor = lambda: dict(scene_path=str(self.frame),
            custom_path=str(self.frame), custom_source=self.state.snapshot()["html_url"],
            custom_revision=1, custom_ready=True)
        controller = self.open()
        self.assertTrue(wait_until(lambda: controller.bridge.read_status().get("custom_sequence", 0) > 0,
                                  pump=self.app.processEvents))
        before = controller.bridge.read_status()["custom_sequence"]
        time.sleep(0.4)
        after = controller.bridge.read_status()["custom_sequence"]
        self.assertGreater(after - before, 16)

    def test_child_exits_after_operator_connection_disappears(self):
        controller = self.open()
        controller.bridge.close()
        self.assertTrue(wait_until(lambda: controller._closed, 4, self.app.processEvents))
        self.assertFalse(self.owners)

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is required for the video fixture")
    def test_video_and_pcm_continue_during_parent_gui_stall(self):
        path = self.root / "test.mp4"
        subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-y", "-f", "lavfi",
            "-i", "testsrc2=size=160x90:rate=30", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
            "-t", "6", "-c:v", "mpeg4", "-c:a", "aac", str(path)], check=True, timeout=30)
        self.state.update(content_type="announcement", media_kind="video", video_url="/user-assets/test.mp4",
            announcement_playback_updated_at=time.time(), announcement_duration=6.)
        controller = self.open()
        self.assertTrue(wait_until(lambda: controller.bridge.read_status().get("video_ready")
            and controller.bridge.read_status().get("video_position_ms", 0) > 100, 5, self.app.processEvents))
        before = controller.bridge.read_status()["video_position_ms"]
        self.ingress.take()
        time.sleep(0.4)
        after = controller.bridge.read_status()["video_position_ms"]
        self.assertGreater(after - before, 200)
        self.assertTrue(self.ingress.take()[1], "child PCM did not reach parent ingress")
        self.state.update(announcement_playback_position=5.6,
            announcement_playback_updated_at=time.time(), announcement_playback_revision=2)
        # EOF must reach the authoritative parent even while its GUI is stalled.
        self.assertTrue(wait_until(lambda: self.state.snapshot()["announcement_playback_state"] == "ended", 2))
        self.state.update(content_type="bible", media_kind="", content_revision=2)
        self.assertTrue(controller.release_assets(self.root))
        self.assertEqual(controller.bridge.read_status().get("video_source"), "")


if __name__ == "__main__":
    unittest.main()
