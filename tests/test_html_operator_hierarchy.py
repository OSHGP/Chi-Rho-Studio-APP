"""Real Qt/controller checks with a package stand-in; no CEF or map is started."""

import copy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QPushButton, QWidget
from chi_rho_studio.html_operator_controls import (
    HtmlOperatorController,
    HtmlOperatorWindow,
)
from chi_rho_studio.html_view_memory import HtmlViewMemory
from chi_rho_studio.i18n import TranslationManager

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]


class Session(QObject):
    operatorStateReady = Signal(dict)
    viewStateReady = Signal(dict)
    frameReady = Signal(QImage)

    def __init__(self):
        super().__init__()
        self._operator_bridge_version = self._view_bridge_version = 1
        self._generation, self._current_url = 1, "file:///map/index.html"
        self._suppress_frames = self._reveal_after_load = False
        self._first_frame_seen = True
        self._last_frame_sequence = 100
        self.commands = []

    def send_command(self, command):
        self.commands.append(command)


class Manager(QObject):
    def __init__(self):
        super().__init__()
        self.session = Session()
        self._snapshot = {"html_url": "/map/index.html", "content_revision": 1}
        self.state = self
        self._live_source, self._live_content_revision = "/map/index.html", 1
        self._custom_visible, self.reveals = True, 0

    def snapshot(self):
        return copy.deepcopy(self._snapshot)

    def _html_source(self, snapshot):
        return snapshot.get("html_url", "")

    def _custom_first_frame_ready(self):
        self._custom_visible = True
        self.reveals += 1


class Package:
    """A test source of menu reports, not an implementation shipped to packages."""

    def __init__(self):
        self.path, self.current = [], None
        self.camera = "640,360,0"
        self.generation = 1

    def state(self):
        page = self.path[-1] if self.path else "root"
        items = [{"id": "overview", "label": "Overview", "enabled": True}]
        if self.path:
            items.insert(0, {"id": "back", "label": "Back", "enabled": True})
        if page == "root":
            items += [{"id": "open", "label": "Regions", "enabled": True}]
        elif page == "regions":
            items += [{"id": "open", "label": "Galilee", "enabled": True}]
        else:
            items += [
                {"id": "nazareth", "label": "Nazareth", "enabled": True},
                {"id": "empty", "label": "Uncaptured", "enabled": False},
            ]
        return {
            "version": 1,
            "title": "Map / " + page,
            "revision": "menu-" + str(self.generation),
            "items": items,
            "current": self.current,
        }

    def activate(self, action):
        if action == "open":
            self.path.append("regions" if not self.path else "galilee")
            self.current = None
            self.generation += 1
        elif action == "back":
            self.path.pop()
            self.current = None
            self.generation += 1
        elif action == "overview":
            self.path = []
            self.current = "overview"
            self.camera = "640,360,0"
            self.generation += 1
        elif action == "nazareth":
            self.current = action
        else:
            raise ValueError("Unavailable action")

    def capture(self):
        return {
            "view": self.camera,
            "menu_path": list(self.path),
            "selected_place": self.current,
        }

    def restore(self, view):
        self.camera, self.path, self.current = (
            view["view"],
            list(view["menu_path"]),
            view["selected_place"],
        )
        self.generation += 1


class HierarchyTests(unittest.TestCase):
    def setUp(self):
        self.clock = patch("time.monotonic", return_value=1000.0)
        self.time = self.clock.start()
        self.addCleanup(self.clock.stop)
        self.manager = Manager()
        self.s = self.manager.session
        self.memory = HtmlViewMemory(self.manager)
        self.manager.view_memory = self.memory
        self.addCleanup(self.memory.shutdown)
        self.c = HtmlOperatorController(self.manager)
        self.c.timer.stop()
        self.addCleanup(self.c.shutdown)
        self.package = Package()
        self.document = 10
        self.c.tick()
        self.reply_operator()
        self.window = HtmlOperatorWindow(
            self.c, TranslationManager(ROOT / "locales", "en-US")
        )
        self.window.show()
        APP.processEvents()
        self.addCleanup(self.window.close)

    def reply_operator(self, *, request=None, menu=None, document=None):
        if request is None:
            self.assertIsNotNone(self.c._pending)
            request = self.c._pending["request"]
        self.s.operatorStateReady.emit(
            {
                "request": request,
                "document": self.document if document is None else document,
                "value": {
                    "ok": True,
                    "state": copy.deepcopy(menu or self.package.state()),
                },
            }
        )

    def click(self, action):
        self.window.buttons[action].click()
        self.assertTrue(self.c.busy)
        command = self.s.commands[-1]
        self.assertTrue(command.startswith("operator-action "))
        self.assertEqual(json.loads(command.partition(" ")[2])["action"], action)
        self.package.activate(action)
        self.reply_operator()

    def view_reply(self, *, after_frame=None):
        pending = self.memory.pending
        self.assertIsNotNone(pending)
        if pending["purpose"] == "restore":
            packet = json.loads(self.s.commands[-1].partition(" ")[2])
            self.package.restore(packet["view"])
        self.s.viewStateReady.emit(
            {
                "request": pending["request"],
                "document": self.document,
                "after_frame": after_frame,
                "value": {
                    "ok": True,
                    "schema": "remote-v1",
                    "view": self.package.capture(),
                },
            }
        )

    def begin_take(self, key="a"):
        revision = self.manager._snapshot["content_revision"] + 1
        snapshot = {
            "html_url": "/map/index.html",
            "content_revision": revision,
            "html_remember_last_view": True,
            "html_view_key": key * 64,
            "html_view_schema": "remote-v1",
        }
        if not self.memory.before_navigation(snapshot, snapshot["html_url"], revision):
            self.view_reply()
            self.assertTrue(
                self.memory.before_navigation(snapshot, snapshot["html_url"], revision)
            )
        self.manager._snapshot = snapshot
        self.manager._live_content_revision = revision
        self.manager._custom_visible = False
        self.s._suppress_frames = True
        self.s._first_frame_seen = False
        self.c.tick()
        self.assertEqual(self.window.buttons, {})
        self.package = Package()
        self.document += 1
        self.s._suppress_frames = False
        self.s._first_frame_seen = True
        if not self.memory.hold_frames:
            self.manager._custom_first_frame_ready()
        self.memory.tick()

    def discover(self):
        self.c.tick()
        self.reply_operator()

    def restore_branch(self):
        self.begin_take("a")
        self.view_reply()
        self.discover()
        self.click("open")
        self.click("open")
        self.click("nazareth")
        expected = self.package.capture()
        self.begin_take("b")
        self.view_reply()
        self.discover()
        self.begin_take("a")
        self.view_reply()  # Initial baked view discovers the new document.
        self.assertEqual(self.memory.pending["purpose"], "restore")
        return expected

    def test_nested_pages_back_overview_and_current_selection_follow_package(self):
        self.assertEqual(self.window.heading.text(), "Map / root")
        self.click("open")
        self.assertEqual(self.window.buttons["open"]._label, "Galilee")
        self.click("open")
        self.assertEqual(self.window.heading.text(), "Map / galilee")
        self.assertFalse(self.window.buttons["empty"].isEnabled())
        self.click("nazareth")
        self.assertTrue(self.window.buttons["nazareth"].isChecked())
        self.click("back")
        self.assertEqual(self.window.heading.text(), "Map / regions")
        self.click("overview")
        self.assertEqual(self.window.heading.text(), "Map / root")
        self.assertTrue(self.window.buttons["overview"].isChecked())

    def test_same_action_id_on_new_page_rejects_old_revision_callback(self):
        revision, identity = self.c.menu["revision"], (self.c.identity, self.c.document)
        self.click("open")
        count = len(self.s.commands)
        self.assertFalse(self.c.activate("open", revision, identity))
        self.assertEqual(len(self.s.commands), count)
        self.assertTrue(self.c.activate("open", self.c.menu["revision"], identity))

    def test_pending_page_change_disables_all_buttons_and_prevents_double_action(self):
        self.window.buttons["open"].click()
        self.assertTrue(all(not b.isEnabled() for b in self.window.buttons.values()))
        self.assertEqual(self.c.status, "pending")
        count = len(self.s.commands)
        self.window.buttons["open"].click()
        self.assertFalse(
            self.c.activate(
                "open", self.c.menu["revision"], (self.c.identity, self.c.document)
            )
        )
        self.assertEqual(len(self.s.commands), count)
        self.package.activate("open")
        self.reply_operator()
        self.assertTrue(self.window.buttons["open"].isEnabled())

    def test_late_poll_cannot_replace_action_result_with_previous_page(self):
        self.c._next_poll = 0
        self.c.tick()
        poll = self.c._pending["request"]
        old = self.package.state()
        self.window.buttons["open"].click()
        self.reply_operator(request=poll, menu=old)
        self.assertTrue(self.c.busy)
        self.package.activate("open")
        self.reply_operator()
        self.assertEqual(self.window.heading.text(), "Map / regions")
        self.reply_operator(request=poll, menu=old)
        self.assertEqual(self.window.heading.text(), "Map / regions")

    def test_selection_only_update_keeps_buttons_and_keyboard_focus(self):
        self.click("open")
        self.click("open")
        button = self.window.buttons["nazareth"]
        self.window.activateWindow()
        button.setFocus()
        APP.processEvents()
        self.click("nazareth")
        self.assertIs(self.window.buttons["nazareth"], button)
        self.assertIs(APP.focusWidget(), button)
        self.assertTrue(button.isChecked())

    def test_ack_does_not_reclaim_focus_from_another_remote_control(self):
        self.click("open")
        self.click("open")
        button = self.window.buttons["nazareth"]
        self.window.activateWindow()
        button.setFocus()
        APP.processEvents()
        button.click()
        close = self.window.findChild(QDialogButtonBox).button(
            QDialogButtonBox.StandardButton.Close
        )
        close.setFocus()
        APP.processEvents()
        self.package.activate("nazareth")
        self.reply_operator()
        self.assertIs(APP.focusWidget(), close)

    def test_ack_does_not_activate_remote_after_operator_changes_windows(self):
        self.click("open")
        self.click("open")
        button = self.window.buttons["nazareth"]
        self.window.activateWindow()
        button.setFocus()
        APP.processEvents()
        button.click()
        other = QWidget()
        other_button = QPushButton("Other window", other)
        self.addCleanup(other.close)
        other.show()
        other.activateWindow()
        other_button.setFocus()
        APP.processEvents()
        self.package.activate("nazareth")
        self.reply_operator()
        self.assertIs(APP.activeWindow(), other)
        self.assertIs(APP.focusWidget(), other_button)

    def test_focus_is_not_returned_to_a_button_that_becomes_unavailable(self):
        self.click("open")
        self.click("open")
        button = self.window.buttons["nazareth"]
        self.window.activateWindow()
        button.setFocus()
        APP.processEvents()
        button.click()
        self.package.activate("nazareth")
        menu = self.package.state()
        next(item for item in menu["items"] if item["id"] == "nazareth")[
            "enabled"
        ] = False
        self.reply_operator(menu=menu)
        self.assertFalse(self.window.buttons["nazareth"].isEnabled())
        self.assertIsNot(APP.focusWidget(), button)

    def test_closed_remote_reopens_at_latest_page_without_replaying_actions(self):
        self.window.close()
        self.assertFalse(self.window._subscribed)
        self.package.activate("open")
        self.c._next_poll = 0
        self.c.tick()
        self.reply_operator()
        count = len(self.s.commands)
        self.window.show()
        APP.processEvents()
        self.assertEqual(self.window.heading.text(), "Map / regions")
        self.assertEqual(len(self.s.commands), count)

    def test_branch_and_selection_restore_with_unchanged_camera_before_menu_discovery(
        self,
    ):
        expected = self.restore_branch()
        self.assertEqual(expected["view"], self.package.camera)
        before = len([cmd for cmd in self.s.commands if cmd.startswith("operator-")])
        self.c.tick()
        self.assertIsNone(self.c._pending)
        self.assertEqual(self.window.buttons, {})
        self.view_reply(after_frame="100")
        self.assertTrue(self.memory.hold_frames)
        self.c.tick()
        self.assertIsNone(self.c._pending)
        self.assertEqual(
            len([cmd for cmd in self.s.commands if cmd.startswith("operator-")]), before
        )
        self.s._last_frame_sequence = 102
        self.s.frameReady.emit(QImage())
        self.assertFalse(self.memory.hold_frames)
        self.discover()
        self.assertEqual(self.package.capture(), expected)
        self.assertEqual(self.window.heading.text(), "Map / galilee")
        self.assertTrue(self.window.buttons["nazareth"].isChecked())

    def test_static_branch_restore_keeps_bounded_no_paint_fallback(self):
        self.restore_branch()
        self.view_reply(after_frame="100")
        self.time.return_value += 0.26
        self.memory.tick()
        self.assertFalse(self.memory.hold_frames)
        self.discover()
        self.assertEqual(self.window.heading.text(), "Map / galilee")

    def test_same_url_new_take_rejects_old_menu_callback_after_restore(self):
        self.begin_take("a")
        self.view_reply()
        self.discover()
        revision, identity = self.c.menu["revision"], (self.c.identity, self.c.document)
        self.begin_take("b")
        self.view_reply()
        self.discover()
        count = len(self.s.commands)
        self.assertFalse(self.c.activate("open", revision, identity))
        self.assertEqual(len(self.s.commands), count)

    def test_late_menu_reply_during_restore_cannot_reveal_previous_branch(self):
        self.begin_take("a")
        self.view_reply()
        self.discover()
        self.click("open")
        self.click("open")
        self.c._next_poll = 0
        self.c.tick()
        request, old = self.c._pending["request"], self.package.state()
        self.begin_take("b")
        self.view_reply()
        self.discover()
        self.begin_take("a")
        self.view_reply()
        self.reply_operator(request=request, menu=old, document=self.document - 2)
        self.assertIsNone(self.c.menu)
        self.assertEqual(self.window.buttons, {})
        self.view_reply(after_frame="100")
        self.s._last_frame_sequence = 102
        self.s.frameReady.emit(QImage())
        self.discover()
        self.assertEqual(self.window.heading.text(), "Map / galilee")


if __name__ == "__main__":
    unittest.main()
