"""Exercise the shared alignment payload in the real renderer helpers."""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from chi_rho_studio.state import OutputState

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "templates/standard_renderer/index.html").read_text()
shell = (ROOT / "templates/standard_renderer/output_shell.html").read_text()
node = shutil.which("node")
if not node:
    raise SystemExit("Node.js is required for the renderer contract check.")

def row(book, chapter, anchor, label, text):
    return {"book_name": book, "chapter": chapter, "verse": anchor, "verse_label": label, "text": text}

state = OutputState()
state.set_parallel_options(True, "SECOND", "side_by_side")
state.show({
    "type": "bible", "translation": "PRIM", "direction": "ltr",
    "parallel_translation": "SECOND", "parallel_direction": "rtl",
    "verses": [
        row("Hebrews", 7, 1, "1", "PrimarySeven"),
        row("Hebrews", 8, 1, "1", "PrimarySplit"),
        row("Hebrews", 8, 1, "1a", "PrimarySuffix"),
        row("Hebrews", 8, 3, "3", "PrimaryUnmatched"),
    ],
    "parallel_verses": [
        row("Second", 7, 1, "1", "SecondarySeven"),
        row("Second", 8, 1, "1-2", "SecondaryBridge"),
    ],
})
snapshots = [state.snapshot()]
assert state.step_continuous_focus(1)
snapshots.append(state.snapshot())
assert state.step_continuous_focus(1)
snapshots.append(state.snapshot())

escape = source[source.index("function escapeHtml("):source.index("\n}", source.index("function escapeHtml(")) + 2]
helpers = source[source.index("function actualVerseReference("):source.index("function syncTextReveal(")]
signature = source[source.index("function renderDomSignature("):source.index("function settingsMediaPlaceholderLabel(")]
shell_focus = re.search(
    r'    const aligned = state.content_type.*\n    const activeVerseIndex = .*;', shell
)[0]
script = f"""
const assert = require('node:assert/strict');
const states = {json.dumps(snapshots)};
{escape}
{helpers}
function continuousUsesContext() {{ return false; }}
{signature}
function shellFocus(state) {{
{shell_focus}
return activeVerseIndex;
}}

assert.equal(activeContinuousBibleFooterReference(states[0]), 'Hebrews 7:1 • Second 7:1');
assert.equal(activeContinuousBibleFooterReference(states[1]), 'Hebrews 8:1, 1a • Second 8:1-2');
assert.equal(activeContinuousBibleFooterReference(states[2]), 'Hebrews 8:3');

const first = renderParallelGroup(states[0].parallel_groups[0], states[0]);
assert.match(first, /SecondarySeven/);
assert.doesNotMatch(first, /SecondaryBridge/);

const grouped = renderParallelGroup(states[1].parallel_groups[1], states[1]);
assert.match(grouped, /class="parallel-primary" dir="ltr"/);
assert.match(grouped, /class="parallel-secondary" dir="rtl"/);
assert.match(grouped, /PrimarySplit.*PrimarySuffix/);
assert.equal((grouped.match(/SecondaryBridge/g) || []).length, 1);
assert.match(grouped, /<span class="verse-number">1-2<\\/span>/);

const missing = renderParallelGroup(states[2].parallel_groups[2], states[2]);
assert.match(missing, /PrimaryUnmatched/);
assert.doesNotMatch(missing, /SecondaryBridge/);
assert.match(missing, /<em dir="auto">/);

const rtlPrimary = renderParallelGroup(states[1].parallel_groups[1],
    {{...states[1], direction:"rtl", parallel_direction:"ltr"}});
assert.match(rtlPrimary, /class="parallel-primary" dir="rtl"/);
assert.match(rtlPrimary, /class="parallel-secondary" dir="ltr"/);

const secondaryOnly = {{...states[2], active_verse_index: states[1].active_verse_index }};
assert.notEqual(renderDomSignature(states[1]), renderDomSignature(secondaryOnly));
assert.notEqual(shellFocus(states[1]), shellFocus(secondaryOnly));
assert.equal(activeContinuousBibleFooterReference({{...states[0], parallel_enabled:false}}), 'Hebrews 7:1');
"""

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "renderer-check.js"
    path.write_text(script)
    subprocess.run([node, str(path)], check=True)
    for template in (source, shell):
        for body in re.findall(r"<script[^>]*>(.*?)</script>", template, re.S):
            path.write_text(body)
            subprocess.run([node, "--check", str(path)], check=True)
print("Cross-chapter shared renderer alignment checks passed.")
