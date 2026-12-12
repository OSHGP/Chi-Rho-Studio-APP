from __future__ import annotations
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chi_rho_studio.scene_styles import normalize_presentation_appearance
from chi_rho_studio.state import OutputState

class PresentationSizeTests(unittest.TestCase):
    def test_existing_settings_keep_large_and_invalid_sizes_fall_back(self):
        for value in (None, {}, {"card_size": "small"}, {"card_size": None}):
            self.assertEqual(normalize_presentation_appearance(value)["card_size"], "large")

    def test_fullscreen_survives_saved_settings_and_output_handoff(self):
        for mode in ("follow", "fixed"):
            saved = json.loads(json.dumps(normalize_presentation_appearance({"card_size": "fullscreen", "card_mode": mode})))
            state = OutputState()
            before = state.snapshot()
            state.set_presentation_appearance(saved, {"id": "gradient"}, {"id": "frosted_glass"})
            after = state.snapshot()
            self.assertEqual(after["presentation_card_size"], "fullscreen")
            self.assertEqual(after["presentation_card_mode"], mode)
            for key in ("card_size", "card_width", "card_height", "card_position", "font_size"):
                self.assertEqual(after[key], before[key])

    def test_switch_back_to_large_and_direct_invalid_handoff(self):
        state = OutputState()
        for size, expected in (("fullscreen", "fullscreen"), ("large", "large"), ("unknown", "large")):
            state.set_presentation_appearance({"card_size": size}, {"id": "gradient"}, {"id": "plain_panel"})
            self.assertEqual(state.snapshot()["presentation_card_size"], expected)

    def test_translations_and_blur_note_exist_in_both_languages(self):
        for locale in ("en-US", "ru-RU"):
            data = json.loads((ROOT / "locales" / (locale + ".json")).read_text())
            for key in ("card_size_fullscreen", "card_size_large", "card_size_tip"):
                self.assertTrue(data["settings"]["presentation"][key])
            self.assertIn("OBS", data["settings"]["styles"]["card_blur_tip"])
            self.assertIn("CRS", data["settings"]["styles"]["card_blur_tip"])

if __name__ == "__main__": unittest.main()
