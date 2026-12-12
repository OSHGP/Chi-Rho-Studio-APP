from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
EN = json.loads((ROOT / "locales" / "en-US.json").read_text(encoding="utf-8"))
RU = json.loads((ROOT / "locales" / "ru-RU.json").read_text(encoding="utf-8"))

assert SOURCE.count('self.background_motion_group = QGroupBox(') >= 2
assert SOURCE.count('self.background_text_group = QGroupBox(') >= 2
assert SOURCE.count('self.background_motion_group.setVisible(') >= 2
assert SOURCE.count('self.background_text_group.setVisible(') >= 2
assert SOURCE.count('self.motion_travel_slider.setVisible(') >= 2
assert SOURCE.count('self.background_dim_strength_slider.setVisible(') >= 2
assert EN["settings"]["styles"]["automatic_dimming"] == "Dim behind text"
assert RU["settings"]["styles"]["automatic_dimming"] == "Затемнять за текстом"
assert EN["settings"]["styles"]["text_section"] == "Text"
assert RU["settings"]["styles"]["text_section"] == "Текст"

print("Background settings grouping contract tests passed.")
