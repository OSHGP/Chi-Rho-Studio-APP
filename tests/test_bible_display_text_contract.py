"""Legacy USFM cleanup at the Scripture display boundary."""

from contextlib import closing
from copy import deepcopy
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

from chi_rho_studio.card_sizing import library_card_sizing_sample
from chi_rho_studio.database import BibleDatabase
from chi_rho_studio.main_window import MainWindow, SettingsDialog
from chi_rho_studio.output_server_settings import save_output_server_settings
from chi_rho_studio.service_plans import _packaged_bible_payload
from chi_rho_studio.state import OutputState
from chi_rho_studio.workspace import WorkspaceManager


RAW = r'In the beginning the \+w LORD|strong="H3068"\+w* , spoke.'
CLEAN = "In the beginning the LORD, spoke."
RAW_SECONDARY = r'Then \w God|lemma="god"\w* answered.'
CLEAN_SECONDARY = "Then God answered."
RAW_ORIGINAL = r'\w אֱלֹהִים|strong="H430"\w* בָּרָא.'
CLEAN_ORIGINAL = "אֱלֹהִים בָּרָא."
PLAIN = "A plain verse remains exactly as designed."


class BibleDisplayTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def install(self, db, abbreviation, verses, direction="ltr"):
        return db.replace_translation(
            {"abbreviation": abbreviation, "direction": direction},
            [("GEN", "Genesis", 1, 1, verse, label, text, 0) for verse, label, text in verses],
        )

    def stored_identity(self, db):
        with closing(db.connect()) as conn:
            rows = conn.execute("SELECT * FROM verses ORDER BY id")
            fingerprints = conn.execute("SELECT id, content_fingerprint FROM translations ORDER BY id")
            return [tuple(row) for row in rows], [tuple(row) for row in fingerprints]

    def tear_down_window(self, window):
        self.app.processEvents()
        window._restart_in_progress = True
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def test_host_guest_and_saved_queue_render_with_clean_text_without_rewriting(self):
        workspace = WorkspaceManager(self.root / "workspace")
        paths = workspace.open()
        save_output_server_settings(paths.root, {"auto_select_port": True})
        host = BibleDatabase(paths.bibles_db)
        host_id = self.install(host, "RAW", [(1, "1", RAW), (2, "2", PLAIN)])
        self.install(host, "PAR", [(1, "1", RAW_SECONDARY)])
        self.install(host, "WLC", [(1, "1", RAW_ORIGINAL)], "rtl")
        original_host_identity = self.stored_identity(host)

        window = MainWindow(workspace)
        self.addCleanup(self.tear_down_window, window)
        self.app.processEvents()
        window._load_translations("RAW")
        window.original_text_ot_source = "WLC"
        saved = host.passage(host_id, "GEN", 1, 2, 2)
        window._load_bible_queue_item_into_editor(saved)
        self.assertEqual(window.reference_search.text(), "Genesis 1:2")

        window.reference_search.setText("Genesis 1:1")
        prepared = window._prepared_item()
        self.assertEqual(prepared["verses"][0]["text"], CLEAN)

        # An old plan can already contain marker text in its saved payload.
        old_snapshot = deepcopy(prepared)
        old_snapshot["verses"][0]["text"] = RAW
        window._normalize_loaded_queue_item(old_snapshot)
        self.assertEqual(old_snapshot["verses"][0]["text"], RAW)
        before_render = deepcopy(old_snapshot)

        output = OutputState()
        window._render_queue_item_into_state(saved, output)
        self.assertEqual(output.snapshot()["active_verse_index"], 1)
        output.set_scroll_mode("verse_by_verse")
        self.assertTrue(output.step_verse(-1))
        self.assertEqual(output.snapshot()["active_verse_index"], 0)
        self.assertEqual([v["text"] for v in output.snapshot()["verses"]], [CLEAN, PLAIN])
        self.assertEqual(window._queue_thumbnail_renderer_state(old_snapshot)["verses"][0]["text"], CLEAN)
        self.assertEqual(old_snapshot, before_render)

        guest = BibleDatabase(self.root / "guest.sqlite")
        guest_id = self.install(guest, "RAW", [(1, "1", RAW_SECONDARY)])
        self.install(guest, "PAR", [(1, "1", RAW_ORIGINAL)], "rtl")
        original_guest_identity = self.stored_identity(guest)
        window.guest_bible_db = guest
        self.addCleanup(setattr, window, "guest_bible_db", None)
        self.assertEqual(window._translation_key_for_item(dict(old_snapshot, _bible_source="guest")),
                         ("guest", guest_id))
        for mode, source, secondary, direction, route, primary in (
            ("parallel", "PAR", CLEAN_SECONDARY, "ltr", "host", CLEAN),
            ("original", "ORIGINAL", CLEAN_ORIGINAL, "rtl", "host", CLEAN),
            ("parallel", "PAR", CLEAN_ORIGINAL, "rtl", "guest", CLEAN_SECONDARY),
        ):
            for layout in ("stacked", "side_by_side"):
                with self.subTest(mode=mode, layout=layout, route=route):
                    occurrence = dict(old_snapshot, display_mode=mode, parallel_layout=layout,
                                      parallel_source=source, _bible_source=route, _parallel_bible_source=route)
                    output = OutputState()
                    window._render_queue_item_into_state(occurrence, output)
                    state = output.snapshot()
                    self.assertEqual(state["verses"][0]["text"], primary)
                    self.assertEqual(state["parallel_verses"][0]["text"], secondary)
                    self.assertEqual((state["direction"], state["parallel_direction"]), ("ltr", direction))

        detached = deepcopy(old_snapshot)
        detached["translation"] = "MISSING"
        before = deepcopy(detached)
        output = OutputState()
        window._render_queue_item_into_state(detached, output)
        self.assertEqual(output.snapshot()["verses"][0]["text"], CLEAN)
        self.assertEqual(detached, before)

        self.assertEqual(self.stored_identity(host), original_host_identity)
        self.assertEqual(self.stored_identity(guest), original_guest_identity)
        self.assertEqual(_packaged_bible_payload(host, host_id)["verses"][0][6], RAW)

    def test_settings_and_sizing_choose_and_measure_clean_text(self):
        db = BibleDatabase(self.root / "preview.sqlite")
        marked_short = r'\w Yes|lemma="' + "unused attribute " * 20 + r'"\w*. '
        rows = [(1, "1", marked_short), (2, "2", "Small."), (2, "2a", PLAIN)]
        self.install(db, "RAW", rows)
        original = self.stored_identity(db)
        appearance = SimpleNamespace(
            _default_bible="RAW", database=db, _appearance_bible_preview_cache=None,
            scene_style_editors={"bible": SimpleNamespace(values=lambda: {
                "card_size": "auto_height", "card_width": 23, "font_size": 90,
            })}, _scene_assigned_theme_for_preview=lambda _: {},
            appearance_preview=SimpleNamespace(sample_length_combo=SimpleNamespace()),
        )
        short = SettingsDialog._appearance_bible_preview_sample
        appearance.appearance_preview.sample_length_combo.currentData = lambda: "short"
        self.assertEqual([v["text"] for v in short(appearance)["verses"]], ["Yes.", "Small.", PLAIN])

        appearance.appearance_preview.sample_length_combo.currentData = lambda: "long"
        fallback = db.preview_passage("RAW", longest=True)["verses"][0]
        self.assertEqual((fallback["verse_label"], fallback["text"]), ("2a", PLAIN))
        sample = short(appearance)["verses"][0]
        self.assertEqual((sample["verse_label"], sample["text"]), ("2a", PLAIN))

        # The same sizing inputs after an already-clean import must give the
        # same winner and measures, including on the Side by Side width.
        clean_db = BibleDatabase(self.root / "clean.sqlite")
        self.install(clean_db, "CLEAN", [(1, "1", "Yes."), *rows[1:]])
        for card_size in ("auto_height", "auto_width"):
            style = {"card_size": card_size, "card_width": 23, "card_height": 20,
                     "font_size": 90, "parallel_enabled": True,
                     "parallel_layout": "side_by_side"}
            measured = library_card_sizing_sample((db,), "bible", style, {})
            clean = library_card_sizing_sample((clean_db,), "bible", style, {})
            self.assertEqual(measured["text"], PLAIN)
            self.assertEqual(measured["requirements"], clean["requirements"])
            selected = db.preview_passage("RAW", longest=True, longest_verse_id=measured["verse"]["id"])
            self.assertEqual((selected["verses"][0]["verse_label"], selected["verses"][0]["text"]),
                             ("2a", PLAIN))
        self.assertEqual(self.stored_identity(db), original)


if __name__ == "__main__":
    unittest.main()
