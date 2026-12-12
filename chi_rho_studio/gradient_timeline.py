"""App-owned Quiet Gradient motion; independent of media transport and renderers."""
from __future__ import annotations

import math
import time


def normalize_gradient_phase(value):
    """Both wash layers repeat after 100 first-layer cycles."""
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return value % 100.0 if math.isfinite(value) and value >= 0 else 0.0


class GradientTimeline:
    def __init__(self, clock=None):
        self.clock = clock or time.monotonic
        self.at = self.clock()
        self.phase = 0.0
        self.rate = 0.0
        self.seed = None

    def sample(self, state: dict, timestamp: float) -> dict:
        now = self.clock()
        self.phase += max(0.0, now - self.at) * self.rate
        self.at = now
        if "background_gradient_phase" in state:
            seed = normalize_gradient_phase(state["background_gradient_phase"])
            if self.seed != seed or not state.get("background_animate", True):
                self.phase = seed
            self.seed = seed
        try:
            speed = float(state.get('background_motion_speed', 35))
        except (ValueError, TypeError):
            speed = 35.0
        speed = max(1.0, min(100.0, speed)) if math.isfinite(speed) else 35.0
        gentle = bool(state.get('background_reduced_motion') and
                      state.get('background_capabilities', {}).get('reduced_motion'))
        duration = 90 * (6 / 90) ** ((speed - 1) / 99) * (2 if gentle else 1)
        # Keep a phase while another Background/Idle is displayed. Visibility
        # is local to each renderer and must never pause the shared playhead.
        self.rate = 1 / duration if state.get('background_animate', True) else 0.0
        return dict(phase=self.phase, rate=self.rate, timestamp=timestamp)


class GradientDraft:
    """Details-owned animation; only returned values can be committed by the UI."""
    def __init__(self, phase=0.0, clock=None):
        self.timeline = GradientTimeline(clock)
        self.phase = normalize_gradient_phase(phase)
        self.state = None
        self.snapshot = None

    def update(self, values, capabilities):
        stamp = time.time()
        if self.state is not None:
            previous = self.timeline.sample(self.state, stamp)
            if self.state["background_animate"] and not values.get("animate", True):
                self.phase = normalize_gradient_phase(previous["phase"])
        self.state = dict(background_animate=bool(values.get("animate", True)),
                          background_motion_speed=values.get("motion_speed", 50),
                          background_reduced_motion=bool(values.get("reduced_motion", False)),
                          background_capabilities=capabilities,
                          background_gradient_phase=self.phase)
        self.snapshot = self.timeline.sample(self.state, stamp)
        return {**values, "gradient_phase": self.phase}
