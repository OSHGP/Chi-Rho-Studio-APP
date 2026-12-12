from __future__ import annotations

from pathlib import Path


project_root = Path(__file__).resolve().parents[1]
renderer = (
    project_root
    / "templates"
    / "standard_renderer"
    / "index.html"
).read_text(encoding="utf-8")


# Settings Preview alone owns this draft CRS scene-state transport.
assert "function postSettingsPreviewSceneState(state)" in renderer

helper = renderer.split(
    "function postSettingsPreviewSceneState(state) {",
    1,
)[1].split(
    "function postCurrentSettingsPreviewSceneState()",
    1,
)[0]

assert 'role !== "settings-preview"' in helper
assert 'String(state.content_type || "") !== "announcement"' in helper
assert 'resolvedMediaKind(state) !== "html"' in helper
assert "const sceneState = state.crs_scene_state;" in helper

# Python validates/builds the public protocol object. JavaScript forwards the
# supplied object directly instead of manufacturing a second scene-state shape.
assert 'mediaHtml.contentWindow.postMessage(sceneState, "*");' in helper
assert '"chi-rho-scene-state"' not in helper
assert '"chi-rho-studio.scene-state"' not in helper
assert "JSON.stringify(sceneState)" not in helper

# Initial/new iframe navigation must receive the state after its document loads.
assert "function postCurrentSettingsPreviewSceneState()" in renderer
assert "postSettingsPreviewSceneState(currentState);" in renderer
assert (
    'mediaHtml.addEventListener(\n'
    '    "load",\n'
    '    postCurrentSettingsPreviewSceneState\n'
    '  );'
    in renderer
)

# Draft updates to an already-loaded scene are also delivered immediately.
settings_preview_block = renderer.split(
    "window.ChiRhoSettingsPreview = {",
    1,
)[1].split(
    "window.dispatchEvent",
    1,
)[0]

assert (
    "render(state, {scheduleTextFit: !continuousTextPreview});\n"
    "    postSettingsPreviewSceneState(state);"
    in settings_preview_block
)

# B2 must not extend delivery into the normal live renderer path.
# The state-specific call appears exactly once, inside Settings Preview.
assert renderer.count("postSettingsPreviewSceneState(state);") == 1

print("CRS HTML scene-state Settings-preview delivery contract tests passed.")
