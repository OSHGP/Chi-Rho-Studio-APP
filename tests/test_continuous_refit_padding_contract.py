"""Delayed Continuous refits must not paint typography fitted to centering padding."""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "templates/standard_renderer/index.html").read_text()
node = shutil.which("node")
if not node:
    raise SystemExit("Node.js is required for the renderer contract check.")

def function(name):
    # These renderer functions have no nested top-level closing braces.
    return re.search(r"function " + name + r"\([^\n]*\) \{.*?^\}", source, re.S | re.M)[0]

script = r'''const assert = require("node:assert/strict");
const properties = new Map([["padding-top", "150px"], ["padding-bottom", "150px"]]);
const content = {dataset:{},style:{
 removeProperty(key){properties.delete(key);},
}};
const item = {classList:{remove(){},toggle(){}}};
const stage = {classList:{remove(){},add(){}}};
const viewport = {scrollTop:0};
const referenceNode = {textContent:""};
let verseModeFitGeneration = 7;
let currentState = {scroll_mode:"continuous",active_verse_index:0};
let applyingRemoteScroll = false;
let fontSize = 50;
let fits = 0;
const frames = [];
function requestAnimationFrame(callback){frames.push(callback);return frames.length;}
function logicalScrollItems(){return [item];}
function continuousFocusIndex(){return 0;}
function activeContinuousBibleFooterReference(){return null;}
function continuousUsesContext(){return true;}
function fitVerseModeText(){
 fits++;
 fontSize = properties.has("padding-top") || properties.has("padding-bottom") ? 24 : 50;
}
function applyContinuousCenterPadding(){
 properties.set("padding-top", "150px");properties.set("padding-bottom", "150px");
}
function safeFocusedScrollTarget(){return 120;}
function scheduleContinuousLayoutRefresh(){requestAnimationFrame(()=>settleContinuousScrollNow(currentState));}
''' + "\n".join(function(name) for name in (
    "clearContinuousFocusStyles", "resetContinuousTypography",
    "resetVerseModeTypography", "applyContinuousFocusState",
    "settleContinuousScrollNow", "runVerseModeTextFit",
)) + r'''
runVerseModeTextFit(currentState, 7);
assert.equal(fontSize,50,"centering padding must not shrink the font before the next paint");
assert.equal(viewport.scrollTop,120,"focus scroll must settle in the same task");
assert.equal(properties.get("padding-top"),"150px","centering is restored");
assert.equal(fits,1);
for (let i=0;i<3;i++) runVerseModeTextFit(currentState,7);
assert.equal(fontSize,50,"repeated delayed passes stay stable");
const before=fits;
runVerseModeTextFit(currentState,6);
assert.equal(fits,before,"stale fit generations are ignored");
properties.delete("padding-top");properties.delete("padding-bottom");
runVerseModeTextFit({scroll_mode:"verse_by_verse"},7);
assert.equal(fits,before+1,"Verse by Verse retains its fitting path");
'''
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "refit-check.js"
    path.write_text(script)
    subprocess.run([node, str(path)], check=True)
print("Continuous refit padding checks passed.")
