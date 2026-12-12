import ast
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")

assert "def _consume_opening_passage_add_request(self, item: dict)" in MAIN
assert 'if not bool(item.get("opening_passage", False)):' in MAIN
assert 'checkbox.setChecked(False)' in MAIN

main_window = next(node for node in ast.parse(MAIN).body
                   if isinstance(node, ast.ClassDef) and node.name == "MainWindow")
names = {"quick_add_next", "quick_add_end", "_replace_selected_queue_item"}
methods = {node.name: ast.get_source_segment(MAIN, node)
           for node in main_window.body if isinstance(node, ast.FunctionDef) and node.name in names}
quick_next = methods["quick_add_next"]
quick_end = methods["quick_add_end"]
replace_selected = methods["_replace_selected_queue_item"]

assert "self._consume_opening_passage_add_request(item)" in quick_next
assert "self._consume_opening_passage_add_request(item)" in quick_end
# Both Update Selected and Update & Take route through the shared replacement path.
assert re.search(r"self\._consume_opening_passage_add_request\(\s*item\s*\)", replace_selected)
assert "if take_live:" in replace_selected

print("Opening Passage one-shot queue-write contract tests passed.")
