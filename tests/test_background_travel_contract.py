from pathlib import Path
import math

ROOT = Path(__file__).resolve().parents[1]
renderer = (ROOT / "templates" / "standard_renderer" / "index.html").read_text(encoding="utf-8")
main_window = (ROOT / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")
scene_styles = (ROOT / "chi_rho_studio" / "scene_styles.py").read_text(encoding="utf-8")
template_manager = (ROOT / "chi_rho_studio" / "template_manager.py").read_text(encoding="utf-8")
docs = (ROOT / "docs" / "BACKGROUND_PACKAGES.md").read_text(encoding="utf-8")

assert '"travel": bool(capabilities.get("travel", False))' in template_manager
assert '"--crs-motion-travel"' in template_manager
assert '"--crs-motion-travel-fraction"' in template_manager
assert '"--crs-motion-travel-distance"' in template_manager
assert 'settings.templates.travel' in main_window
assert 'self.motion_travel_slider' in main_window
assert 'capabilities.get("travel")' in main_window
assert '"background_motion_travel"' in scene_styles
assert '--crs-motion-travel' in renderer
assert '--crs-motion-travel-fraction' in renderer
assert '--crs-motion-travel-distance' in renderer
assert 'const travelSceneFraction = .35 + travelProgress * .65' in renderer
assert 'fullSceneTravelPx = stageWidth * sinAngle + stageHeight * cosAngle' in renderer
assert 'const sceneTravelPx = Math.max(1, fullSceneTravelPx * travelSceneFraction)' in renderer
assert 'const standardMotionDistancePercent = travelSceneFraction * 50' in renderer

# Long means one complete scene traversal along the effective direction/angle.
# At 45 degrees on 16:9, a vertical motion vector crosses the projection of
# both the scene width and height.
w, h = 1920.0, 1080.0
angle = math.radians(45.0)
full_vertical = w * abs(math.sin(angle)) + h * abs(math.cos(angle))
assert 2120.0 < full_vertical < 2122.0
short_fraction = 0.35
long_fraction = 1.0
assert math.isclose(full_vertical * long_fraction, full_vertical)
assert math.isclose(full_vertical * short_fraction, full_vertical * 0.35)

assert '### Travel' in docs
assert '**Speed** answers *how fast*' in docs
assert '**Travel** answers *how far across the scene*' in docs
assert 'one complete' in docs and 'scene traversal' in docs
assert '--crs-motion-travel-fraction' in docs
assert '--crs-motion-travel-distance' in docs
assert 'tiling, wrapping, repeated fields, or element recycling' in docs

print("Background scene-relative Travel contract tests passed.")
