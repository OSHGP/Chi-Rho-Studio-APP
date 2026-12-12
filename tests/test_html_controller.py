"""Real Qt v2 Controller and canonical routing; no CEF/OBS is started."""

import copy
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox
from chi_rho_studio.cef_custom_html import CefCustomHtmlSession
from chi_rho_studio.html_operator_contract import action_allowed, normalize_controller
from chi_rho_studio.html_operator_controls import (
    HtmlOperatorController,
    HtmlOperatorWindow,
)
from chi_rho_studio.main_window import MainWindow
from chi_rho_studio.i18n import TranslationManager
from test_html_operator_controls import Session, MENU as V1
import test_html_operator_shortcuts as keyboard

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]
MENU = json.loads((ROOT / "tests/fixtures/controller_v2.json").read_text())


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.session = Session()
        self.session._operator_bridge_version = 2
        self.snapshot = {
            "content_revision": 1,
            "html_url": "/map/index.html",
            "html_view_key": "a" * 64,
            "html_remember_last_view": True,
        }
        self.manager = SimpleNamespace(
            session=self.session,
            state=SimpleNamespace(snapshot=lambda: copy.deepcopy(self.snapshot)),
            _live_source="/map/index.html",
            _live_content_revision=1,
            _custom_visible=True,
            _html_source=lambda value: value.get("html_url"),
        )
        self.c = HtmlOperatorController(self.manager)
        self.c.timer.stop()
        self.addCleanup(self.c.shutdown)
        self.menu = copy.deepcopy(MENU)
        self.c.tick()
        self.reply()
        self.w = HtmlOperatorWindow(
            self.c, TranslationManager(ROOT / "locales", "en-US")
        )
        self.addCleanup(self.w.close)
        self.w.show()
        self.w.activateWindow()
        APP.processEvents()

    def reply(self, menu=None, document=4):
        self.session.operatorStateReady.emit(
            {
                "request": self.c._pending["request"],
                "document": document,
                "value": {"ok": True, "state": copy.deepcopy(menu or self.menu)},
            }
        )
        APP.processEvents()

    def actions(self):
        return [
            json.loads(line.partition(" ")[2])
            for line in self.session.commands
            if line.startswith("operator-action ")
        ]

    def poll(self):
        self.c._next_poll = 0
        self.c.tick()
        self.reply()

    def tree(self):
        return self.w._rich_body.trees["places"]

    def switch(self, key, remember=True):
        self.snapshot.update(
            content_revision=self.snapshot["content_revision"] + 1,
            html_view_key=key,
            html_remember_last_view=remember,
        )
        self.manager._live_content_revision = self.snapshot["content_revision"]
        self.c.tick()
        self.reply()

    def test_single_click_branch_and_leaf_are_local_double_click_and_enter_send_once(
        self,
    ):
        control = self.tree()
        tree = control.tree
        branch = control.items["regions"]
        QTest.mouseClick(
            tree.viewport(),
            Qt.MouseButton.LeftButton,
            pos=tree.visualItemRect(branch).center(),
        )
        self.assertTrue(branch.isExpanded())
        QTest.mouseDClick(
            tree.viewport(),
            Qt.MouseButton.LeftButton,
            pos=tree.visualItemRect(branch).center(),
        )
        self.assertIs(control.root_item, branch)
        control.enter(control.items["north"])
        leaf = control.items["stop-b"]
        QTest.mouseClick(
            tree.viewport(),
            Qt.MouseButton.LeftButton,
            pos=tree.visualItemRect(leaf).center(),
        )
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.c.menu["controls"][1]["current"], "stop-a")
        QTest.mouseDClick(
            tree.viewport(),
            Qt.MouseButton.LeftButton,
            pos=tree.visualItemRect(leaf).center(),
        )
        self.assertEqual([a["action"] for a in self.actions()], ["stop-b"])
        self.menu["controls"][1]["current"] = "stop-b"
        self.menu["revision"] = "r2"
        self.reply()
        tree.setCurrentItem(control.items["stop-a"])
        QTest.keyClick(tree, Qt.Key.Key_Return)
        self.assertEqual([a["action"] for a in self.actions()], ["stop-b", "stop-a"])

    def test_back_home_breadcrumb_and_keyboard_do_not_change_live_or_anchor(self):
        before = copy.deepcopy(self.snapshot)
        control = self.tree()
        control.enter(control.items["regions"])
        control.enter(control.items["north"])
        self.assertEqual(control.breadcrumb.path, "Places / Regions / North")
        QTest.keyClick(control.tree, Qt.Key.Key_Backspace)
        self.assertIs(control.root_item, control.items["regions"])
        control.home.click()
        self.assertIsNone(control.root_item)
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.snapshot, before)

    def test_checkbox_and_dropdown_send_typed_values_without_rebuilding_or_poll_feedback(
        self,
    ):
        body = self.w._rich_body
        checkbox = body.widgets["cities"]
        combo = body.widgets["era"]
        checkbox.click()
        self.assertIs(self.actions()[-1]["value"], False)
        self.assertFalse(checkbox.isEnabled())
        self.menu["controls"][2]["value"] = False
        self.menu["revision"] = "r2"
        self.reply()
        self.assertIs(self.w._rich_body, body)
        self.assertFalse(checkbox.isChecked())
        combo.activated.emit(1)
        self.assertEqual(self.actions()[-1]["value"], "late")
        self.menu["controls"][3]["value"] = "late"
        self.menu["revision"] = "r3"
        self.reply()
        self.assertEqual(combo.currentData(), "late")
        before = len(self.actions())
        self.poll()
        self.assertEqual(len(self.actions()), before)
        self.assertFalse(combo.model().item(2).isEnabled())

    def test_package_can_override_rejected_or_clamped_value(self):
        checkbox = self.w._rich_body.widgets["cities"]
        checkbox.click()
        self.reply()  # Package retains Cities=true.
        self.assertTrue(checkbox.isChecked())
        self.assertTrue(checkbox.isEnabled())

    def test_disabled_branch_and_invalid_typed_values_are_not_sent(self):
        identity = (self.c.identity, self.c.document)
        for ident, args in [
            ("regions", ()),
            ("closed", ()),
            ("overview", (True,)),
            ("cities", (1,)),
            ("cities", ()),
            ("era", ("future",)),
            ("era", ("unknown",)),
        ]:
            self.assertFalse(self.c.activate(ident, "r1", identity, *args))
        self.assertEqual(self.actions(), [])
        self.menu["controls"][1]["nodes"][0]["enabled"] = False
        self.poll()
        self.assertFalse(self.c.activate("stop-a", "r1", identity))

    def test_delayed_actions_and_retired_widgets_cannot_target_next_occurrence(self):
        body = self.w._rich_body
        checkbox = body.widgets["cities"]
        checkbox.click()
        pending = copy.deepcopy(self.c._pending)
        self.switch("b" * 64)
        before = len(self.actions())
        body.send("cities", True)
        self.session.operatorStateReady.emit(
            {
                "request": pending["request"],
                "document": 4,
                "value": {"ok": True, "state": self.menu},
            }
        )
        self.assertEqual(len(self.actions()), before)
        self.assertEqual(self.c.status, "ready")

    def test_hidden_controller_retires_widget_signals_until_reopened(self):
        body = self.w._rich_body
        self.w.close()
        body.send("overview")
        self.assertEqual(self.actions(), [])
        self.w.show()
        APP.processEvents()
        body.send("overview")
        self.assertEqual(self.actions()[-1]["action"], "overview")

    def test_same_url_document_reload_and_stale_menu_revision_are_rejected(self):
        identity = (self.c.identity, self.c.document)
        self.menu["revision"] = "r2"
        self.poll()
        self.assertFalse(self.c.activate("overview", "r1", identity))
        self.c._next_poll = 0
        self.c.tick()
        self.reply(document=5)
        self.assertFalse(self.c.activate("overview", "r2", identity))

    def test_browsing_memory_is_independent_per_occurrence_and_respects_off(self):
        self.tree().enter(self.tree().items["regions"])
        self.tree().enter(self.tree().items["north"])
        self.switch("b" * 64)
        self.assertIsNone(self.tree().root_item)
        self.tree().enter(self.tree().items["regions"])
        self.tree().enter(self.tree().items["south"])
        self.switch("a" * 64)
        self.assertIs(self.tree().root_item, self.tree().items["north"])
        self.switch("b" * 64)
        self.assertIs(self.tree().root_item, self.tree().items["south"])
        self.switch("c" * 64, remember=False)
        self.tree().enter(self.tree().items["regions"])
        self.switch("c" * 64, remember=False)
        self.assertIsNone(self.tree().root_item)
        self.assertEqual(self.actions(), [])

    def test_tree_only_buttons_only_and_v1_switch_without_stale_controls(self):
        for definitions in ([self.menu["controls"][1]], [self.menu["controls"][0]]):
            self.menu["controls"] = copy.deepcopy(definitions)
            self.poll()
            self.assertEqual(len(self.w._rich_body.widgets), 1)
        self.c._next_poll = 0
        self.c.tick()
        self.reply(V1)
        self.assertIsNone(self.w._rich_body)
        self.assertIn("sinai", self.w.buttons)
        self.w.buttons["sinai"].click()
        self.assertEqual(self.actions()[-1]["action"], "sinai")
        self.assertNotIn("value", self.actions()[-1])

    def test_state_updates_keep_tree_selection_expansion_and_distinct_live_mark(self):
        control = self.tree()
        control.enter(control.items["regions"])
        control.items["north"].setExpanded(True)
        control.tree.setCurrentItem(control.items["stop-b"])
        self.menu["controls"][1]["current"] = "stop-c"
        self.menu["revision"] = "r2"
        self.poll()
        self.assertIs(self.tree(), control)
        self.assertIs(control.tree.currentItem(), control.items["stop-b"])
        self.assertTrue(control.items["north"].isExpanded())
        self.assertTrue(control.items["stop-c"].font(0).bold())
        self.assertFalse(control.items["stop-b"].font(0).bold())
        self.assertEqual(self.actions(), [])

    def test_deep_large_tree_and_rtl_remain_bounded_in_narrow_window(self):
        nodes = [{"id": f"leaf-{i}", "label": "Long place " * 3} for i in range(600)]
        for depth in range(15):
            nodes = [
                {
                    "id": f"branch-{depth}",
                    "label": "Branch " + str(depth),
                    "children": nodes,
                }
            ]
        self.menu["controls"] = [
            {"type": "tree", "id": "large", "label": "Large tree", "nodes": nodes}
        ]
        self.poll()
        self.w.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.w.resize(300, 460)
        APP.processEvents()
        control = self.w._rich_body.trees["large"]
        for depth in reversed(range(15)):
            control.enter(control.items[f"branch-{depth}"])
        self.assertLessEqual(self.w.width(), 320)
        self.assertEqual(control.tree.topLevelItemCount(), 1)
        self.assertEqual(control.root_item.childCount(), 600)
        self.assertEqual(
            control.tree.horizontalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.assertEqual(self.actions(), [])

    def test_tree_only_narrow_window_can_scroll_hidden_content(self):
        self.menu["controls"] = [{
            "type": "tree", "id": "places", "label": "Prepared destination",
            "nodes": [{"id": "long", "label": "A very long destination name " * 5}],
        }]
        self.poll()
        self.w.resize(160, self.w.minimumHeight())
        APP.processEvents()
        control = self.tree()
        self.assertEqual(self.w.width(), 210)
        self.assertEqual(
            self.w.scroll.horizontalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.assertGreater(control.tree.horizontalScrollBar().maximum(), 0)
        self.assertTrue(control.tree.isEnabled())
        self.assertEqual(self.actions(), [])

    def test_v2_requires_new_helper_and_private_parser_has_bounded_larger_reports(self):
        self.session._operator_bridge_version = 1
        self.poll()
        self.assertIsNone(self.c.menu)
        parser = CefCustomHtmlSession.__new__(CefCustomHtmlSession)
        QObject.__init__(parser)
        reports = []
        parser.operatorStateReady.connect(reports.append)
        parser._handle_private_stdout_line("[CEF OSR] OPERATOR_BRIDGE 2")
        self.assertEqual(parser._operator_bridge_version, 2)
        packet = {"request": 1, "value": {"padding": "x" * 40000}}
        parser._handle_private_stdout_line(
            "[CEF OSR] OPERATOR_STATE " + json.dumps(packet)
        )
        parser._handle_private_stdout_line(
            "[CEF OSR] OPERATOR_STATE " + json.dumps({"padding": "x" * 132000})
        )
        self.assertEqual(reports, [packet])


class ContractTests(unittest.TestCase):
    def test_strict_fields_types_ids_icons_choices_and_bounds(self):
        mutations = [
            lambda m: m.update(version=True),
            lambda m: m.update(script="eval"),
            lambda m: m["controls"][0].update(icon="../bad.svg"),
            lambda m: m["controls"][0].update(icon=["map"]),
            lambda m: m["controls"][0].update(type=[]),
            lambda m: m["controls"][0].update(enabled=1),
            lambda m: m["controls"][1].update(current="regions"),
            lambda m: m["controls"][2].update(value=1),
            lambda m: m["controls"][3].update(value="unknown"),
            lambda m: m["controls"][3]["options"].append(
                {"id": "early", "label": "Duplicate"}
            ),
            lambda m: m["controls"][1]["nodes"][0].update(children=[]),
            lambda m: m["controls"][1]["nodes"][0]["children"][0].update(id="overview"),
            lambda m: m["controls"][0].update(label="bad\nlabel"),
        ]
        for change in mutations:
            menu = copy.deepcopy(MENU)
            change(menu)
            with self.subTest(menu=repr(menu)[:200]), self.assertRaises(ValueError):
                normalize_controller(menu)
        for count in (65,):
            with self.assertRaises(ValueError):
                normalize_controller(
                    {
                        **MENU,
                        "controls": [
                            {"id": f"b{i}", "type": "button", "label": "B"}
                            for i in range(count)
                        ],
                    }
                )
        huge = copy.deepcopy(MENU)
        huge["controls"][1]["nodes"] = [
            {"id": f"x{i}", "label": "Ж" * 160} for i in range(1024)
        ]
        huge["controls"][1]["current"] = None
        with self.assertRaises(ValueError):
            normalize_controller(huge)
        nodes = [{"id": "leaf", "label": "Leaf"}]
        for depth in range(16):
            nodes = [{"id": f"b{depth}", "label": "Branch", "children": nodes}]
        with self.assertRaises(ValueError):
            normalize_controller(
                {
                    **MENU,
                    "controls": [
                        {"type": "tree", "id": "tree", "label": "Tree", "nodes": nodes}
                    ],
                }
            )

    def test_inherited_disabled_and_all_control_command_types(self):
        menu = normalize_controller(MENU)
        for ident, args in [
            ("overview", ()),
            ("stop-a", ()),
            ("cities", (False,)),
            ("era", ("late",)),
        ]:
            self.assertTrue(action_allowed(menu, ident, *args))
        menu["controls"][1]["nodes"][0]["enabled"] = False
        self.assertFalse(action_allowed(menu, "stop-a"))

    def test_controller_dropdown_keeps_fkeys_without_changing_other_combo_typing_guards(
        self,
    ):
        from chi_rho_studio.html_operator_widgets import ControllerCombo

        combo = ControllerCombo()
        ordinary = QComboBox()
        self.assertFalse(MainWindow._is_text_entry_widget(combo))
        self.assertTrue(MainWindow._is_item_navigation_widget(combo))
        self.assertTrue(MainWindow._is_text_entry_widget(ordinary))
        combo.setEditable(True)
        self.assertTrue(MainWindow._is_text_entry_widget(combo))


class ControllerShortcutTests(unittest.TestCase):
    def test_local_tree_enter_checkbox_space_combo_arrows_and_crs_f4(self):
        host = keyboard.Host()
        host.show()
        APP.processEvents()
        controller = host._html_operator_controller
        controller.menu = normalize_controller(MENU)
        controller.manager = SimpleNamespace(state=SimpleNamespace(snapshot=lambda: {}))
        calls = []
        controller.activate = lambda action, revision, identity, *value: calls.append(
            (action, value)
        )
        host._open_html_operator_controls()
        remote = host._html_operator_window
        try:
            remote.activateWindow()
            APP.processEvents()
            body = remote._rich_body
            control = body.trees["places"]
            control.enter(control.items["regions"])
            control.enter(control.items["north"])
            control.tree.setCurrentItem(control.items["stop-b"])
            control.tree.setFocus()
            APP.processEvents()
            QTest.keyClick(control.tree, Qt.Key.Key_Return)
            self.assertEqual(calls, [("stop-b", ())])
            self.assertNotIn("show_selected_queue_item", host.events)
            box = body.widgets["cities"]
            box.setFocus()
            APP.processEvents()
            QTest.keyClick(box, Qt.Key.Key_Space)
            self.assertEqual(calls[-1], ("cities", (False,)))
            self.assertNotIn("take_next", host.events)
            combo = body.widgets["era"]
            combo.setFocus()
            APP.processEvents()
            QTest.keyClick(combo, Qt.Key.Key_Down)
            self.assertEqual(calls[-1], ("era", ("late",)))
            QTest.keyClick(combo, Qt.Key.Key_F4)
            self.assertIn(("slot", 3), host.events)
        finally:
            APP.focusChanged.disconnect(host._refresh_operator_shortcuts)
            remote.close()
            host.close()
            host.deleteLater()
            APP.processEvents()


if __name__ == "__main__":
    unittest.main()
