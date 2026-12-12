from __future__ import annotations

from .two_color_gradient import gradient_style_fields

import copy
import threading
import time

from .bible_alignment import align_bible_rows, group_for_record
from .bible_selection import verse_index
from .text_items import text_display_fields

from .theme_data import DEFAULT_THEMES, normalize_theme
from .scene_styles import normalize_scene_image_fit, normalize_background_color, normalize_presentation_appearance
from .presentation_snapshot import project_presentation_state
from .gradient_timeline import GradientTimeline, normalize_gradient_phase
from .idle_branding import CRS_IDLE_LAYOUT, CRS_IDLE_LOGO_URL, VALID_IDLE_LAYOUTS

VALID_SCROLL_MODES = {"continuous", "verse_by_verse"}
VALID_TEXT_THEMES = {"light", "dark"}
VALID_PRESENTATION_MATTES = {"light", "dark"}
VALID_IDLE_FITS = {"contain", "cover", "stretch"}
VALID_PARALLEL_LAYOUTS = {"stacked", "side_by_side"}
VALID_TEXT_LAYOUTS = {"center", "text_left", "text_right", "text_top", "text_bottom"}
VALID_CONTENT_ANCHORS = {"top", "center", "bottom"}
VALID_TEXT_ALIGNMENTS = {"left", "center", "right"}
VALID_PRESENTATION_MODES = {"clean", "mirror"}
VALID_PRESENTATION_BACKGROUNDS = {"scene", "solid", "dark", "light"}
VALID_PRESENTATION_TRANSPARENT_BLANK_MODES = {"idle", "image", "black", "transparent"}
VALID_MOTION_MODES = {"scroll", "orbital"}
ANNOUNCEMENT_START_DELAY_SECONDS = 0.30
VALID_ANNOUNCEMENT_PLAYBACK_STATES = {"stopped", "playing", "paused", "ended"}
VALID_MOTION_DIRECTIONS = {
    "left_to_right",
    "right_to_left",
    "up_to_down",
    "down_to_up",
    "clockwise",
    "counterclockwise",
}


def _bounded_video_volume(value: object, default: int = 100) -> int:
    try:
        return max(0, min(100, int(value)))
    except (TypeError, ValueError):
        return int(default)


class OutputState:
    def __init__(self):
        self._lock = threading.RLock()
        self._text_last_tick = time.monotonic()
        self._text_elapsed = 0.0
        self._gradient_timeline = GradientTimeline()
        now = time.time()
        self._state = {
            "revision": 1,
            "content_revision": 1,
            "output_transition_revision": 0,
            "output_transition_kind": "none",
            "output_transition_duration": 0,
            # False means the transition is local/CRS-only for this take.
            # The public OBS Output URL cuts to the prepared state so an OBS
            # scene transition is not visually stacked with a CRS transition.
            "output_transition_output_enabled": True,
            "overlay_visible": True,
            "blank": False,
            "transparent_blank": False,
            "idle": False,
            "content_type": "bible",
            "reference": "",
            "translation": "KJV",
            "direction": "ltr",
            "hymn_title": "",
            "hymn_number": "",
            "hymn_number_label": "",
            "hymn_title_page_mode": "none",
            "verses": [
                {
                    "book_name": "",
                    "chapter": 0,
                    "verse": 1,
                    "verse_label": "",
                    "text": "Select a passage or add one to the queue.",
                    "paragraph_start": 1,
                }
            ],
            "scroll_top": 0,
            "scroll_mode": "continuous",
            "context_opacity": 35,
            # Continuous mode follows a semantic verse/section focus.  The
            # complete passage remains available for context, but differently
            # shaped outputs do not try to mirror raw pixel scroll positions.
            "active_verse_index": 0,
            # Home/Top returns to the planned Bible starting verse. Hymns and
            # legacy items default to zero. The live Bible scene may contain a
            # wider chapter navigation buffer around that planned range.
            "navigation_home_index": 0,
            "text_theme": "light",
            "frame_when_overlay_hidden": True,
            "presentation_matte": "dark",
            "church_theme": normalize_theme(DEFAULT_THEMES["sanctuary"]),
            "presentation_theme_mode": "fixed",
            "presentation_theme": normalize_theme(DEFAULT_THEMES["morning_light"]),
            "idle_theme": normalize_theme(DEFAULT_THEMES["sanctuary"]),
            "idle_title": "",
            "idle_subtitle": "",
            "idle_logo_url": CRS_IDLE_LOGO_URL,
            "idle_layout": CRS_IDLE_LAYOUT,
            "idle_image_fit": "contain",
            "idle_show_title": False,
            "idle_show_subtitle": False,
            "parallel_enabled": False,
            "parallel_translation": "",
            "parallel_reference": "",
            "parallel_direction": "ltr",
            "parallel_verses": [],
            "parallel_groups": [],
            "parallel_focus_index": 0,
            "parallel_layout": "stacked",
            "text_layout": "text_top",
            "card_position": "top",
            "card_size": "automatic",
            "card_width": 100,
            "card_height": 35,
            "card_fill_edge": True,
            "content_anchor": "center",
            "text_alignment": "left",
            "font_size": 50,
            "line_spacing": 132,
            "aspect_ratio": "16:9",
            "presentation_aspect_ratio": "16:9",
            "presentation_transparent_blank_mode": "idle",
            "presentation_transparent_blank_image_url": "",
            "presentation_transparent_blank_image_fit": "contain",
            "presentation_card_mode": "follow",
            "presentation_card_size": "large",
            "presentation_scroll_mode": "continuous",
            "presentation_context_opacity": 35,
            "presentation_card_id": "plain_panel",
            "presentation_card_blur": 50,
            "presentation_card_frost": 20,
            "presentation_card_ice_coverage": 50,
            "presentation_card_source": "component",
            "presentation_card_image_url": "",
            "presentation_card_image_fit": "cover",
            "presentation_card_stylesheet_url": "",
            "presentation_card_fragment_url": "",
            "presentation_card_script_url": "",
            "presentation_background_mode": "follow",
            "presentation_background_id": "gradient",
            "presentation_background_source": "component",
            "presentation_background_image_url": "",
            "presentation_background_image_fit": "cover",
            "presentation_background_stylesheet_url": "",
            "presentation_background_fragment_url": "",
            "presentation_background_script_url": "",
            "presentation_background_capabilities": {},
            "presentation_background_animate": True,
            "presentation_background_motion_mode": "scroll",
            "presentation_background_motion_direction": "right_to_left",
            "presentation_background_motion_angle": 15,
            "presentation_background_motion_slant": "left",
            "presentation_background_motion_speed": 25,
            "presentation_background_motion_travel": 50,
            "presentation_background_reduced_motion": False,
            "presentation_background_intensity": 45,
            "presentation_background_flare_intensity": 60,
            "presentation_background_rotation": 0,
            "presentation_background_opening_size": 60,
            "presentation_background_color_mode": "theme",
            "presentation_background_custom_color": "#000000",
            "presentation_background_auto_dim": True,
            "presentation_background_dim_strength": 18,
            "presentation_mode": "clean",
            "presentation_background": "scene",
            "background_id": "gradient",
            "background_source": "component",
            "background_image_url": "",
            "background_image_fit": "cover",
            "background_stylesheet_url": "",
            "background_fragment_url": "",
            "background_script_url": "",
            "background_capabilities": {},
            "card_id": "simple_frame",
            "card_blur": 50,
            "card_frost": 20,
            "card_ice_coverage": 50,
            "card_source": "component",
            "card_adaptive_color": False,
            "card_image_url": "",
            "card_image_fit": "cover",
            "card_stylesheet_url": "",
            "card_fragment_url": "",
            "card_script_url": "",
            "background_animate": True,
            "background_motion_mode": "scroll",
            "background_motion_direction": "right_to_left",
            "background_motion_angle": 15,
            "background_motion_slant": "left",
            "background_motion_speed": 35,
            "background_motion_travel": 50,
            "background_reduced_motion": False,
            "background_intensity": 50,
            "background_flare_intensity": 60,
            "background_rotation": 0,
            "background_opening_size": 60,
            "background_color_mode": "theme",
            "background_custom_color": "#000000",
            "background_auto_dim": True,
            "background_dim_strength": 20,
            "media_kind": "",
            "media_url": "",
            "image_url": "",
            "html_url": "",
            "html_audio_allowed": False,
            # Local Preview/Presentation may prepare one upcoming Custom HTML
            # document in a hidden child iframe. OBS/output intentionally ignore
            # this hint and continue using the established output renderer path.
            "local_html_preload_url": "",
            "local_html_preload_revision": 0,
            # Local-only safety gate used by the Custom HTML memory watchdog.
            # Preview/Presentation honor this URL while OBS/output ignore it.
            "local_html_memory_blocked_url": "",
            "media_fit": "contain",
            "video_url": "",
            "video_mode": "fullscreen",
            "video_fit": "contain",
            "media_aspect_ratio": "16:9",
            "video_loop": False,
            "video_muted": False,
            # Runtime-only operator lock; never copied into saved queue items.
            "media_mute_locked": False,

            "video_output_volume": 100,

            "announcement_duration": 0.0,
            "announcement_playback_state": "stopped",
            "announcement_playback_position": 0.0,
            "announcement_playback_updated_at": now,
            "announcement_playback_revision": 1,
            "announcement_resume_after_idle": False,
            "announcement_resume_after_transparent": False,
            "verse_missing_text": "Verse not available in this translation",
        }

    def snapshot(self) -> dict:
        with self._lock:
            self._tick_text_locked()
            snapshot = copy.deepcopy(self._state)
            snapshot["server_time"] = time.time()
            snapshot["gradient_timeline"] = self._gradient_timeline.sample(
                self._state, snapshot["server_time"]
            )
            return snapshot

    def clone(self) -> "OutputState":
        """Return an independent copy for isolated renderer preparation."""
        cloned = OutputState()
        with self._lock:
            self._tick_text_locked()
            cloned._state = copy.deepcopy(self._state)
            cloned._text_elapsed = self._text_elapsed
            cloned._text_last_tick = time.monotonic()
            cloned._gradient_timeline = copy.copy(self._gradient_timeline)
        return cloned

    def presentation_snapshot(self) -> dict:
        """Small locked snapshot for the independent Presentation connection."""
        with self._lock:
            return copy.deepcopy(project_presentation_state(self._state))

    def set_live_media_audio(self, *, volume: int | None = None, muted: bool | None = None) -> None:
        """Adjust live audio without editing the saved item or restarting it.

        show() initializes these values from each taken item's saved policy.
        They are the sole audio state consumed by both output paths.
        """
        with self._lock:
            changed = False
            if volume is not None:
                level = _bounded_video_volume(volume)
                if self._state["video_output_volume"] != level:
                    self._state["video_output_volume"] = level
                    changed = True
            if muted is not None:
                # Explicit live unmute is the speaker's unlock-and-unmute
                # action. Volume-only changes leave the lock intact.
                if not muted and self._state["media_mute_locked"]:
                    self._state["media_mute_locked"] = False
                    changed = True
                if self._state["video_muted"] != bool(muted):
                    self._state["video_muted"] = bool(muted)
                    changed = True
            if changed:
                # Publish audio only; content and transport revisions stay fixed.
                self._state["revision"] += 1

    def set_media_mute_locked(self, locked: bool) -> None:
        """Hold live mute across Takes; unlocking does not unmute this item."""
        with self._lock:
            value = bool(locked) and bool(self._state["video_muted"])
            if self._state["media_mute_locked"] != value:
                self._state["media_mute_locked"] = value
                self._state["revision"] += 1

    def set_local_html_preload(self, url: str) -> None:
        """Publish a local-only Custom HTML preparation hint.

        This deliberately changes only ``revision``. The live scene/content
        revision must remain untouched so OBS/browser output never interprets a
        local Preview/Presentation preload as a scene change.
        """
        value = str(url or "").strip()
        with self._lock:
            if str(self._state.get("local_html_preload_url", "")) == value:
                return
            self._state["local_html_preload_url"] = value
            self._state["local_html_preload_revision"] = int(
                self._state.get("local_html_preload_revision", 0) or 0
            ) + 1
            self._state["revision"] += 1

    def set_local_html_memory_block(self, url: str) -> None:
        """Temporarily block one Custom HTML source in local browser outputs.

        This is a Preview/Presentation safety signal only. It changes the state
        revision so the persistent local renderer can hide/retire the isolated
        child frame, but it deliberately leaves ``content_revision`` untouched
        so OBS/browser output is not treated as a scene change.
        """
        value = str(url or "").strip()
        with self._lock:
            if str(self._state.get("local_html_memory_blocked_url", "")) == value:
                return
            self._state["local_html_memory_blocked_url"] = value
            self._state["revision"] += 1

    def _announcement_position_locked(self, now: float | None = None) -> float:
        now = time.time() if now is None else float(now)
        position = max(0.0, float(self._state.get("announcement_playback_position", 0.0)))
        if self._state.get("announcement_playback_state") == "playing":
            updated_at = float(self._state.get("announcement_playback_updated_at", now))
            position += max(0.0, now - updated_at)
        duration = max(0.0, float(self._state.get("announcement_duration", 0.0)))
        if duration > 0:
            if bool(self._state.get("video_loop", False)):
                position %= duration
            else:
                position = min(position, duration)
        return position

    def _set_announcement_playback_locked(self, playback_state: str, position: float | None = None) -> None:
        if playback_state not in VALID_ANNOUNCEMENT_PLAYBACK_STATES:
            raise ValueError(f"Unsupported announcement playback state: {playback_state}")
        now = time.time()
        if position is None:
            position = self._announcement_position_locked(now)
        duration = max(0.0, float(self._state.get("announcement_duration", 0.0)))
        position = max(0.0, float(position))
        if duration > 0:
            if bool(self._state.get("video_loop", False)) and playback_state == "playing":
                position %= duration
            else:
                position = min(position, duration)
        self._state["announcement_playback_state"] = playback_state
        self._state["announcement_playback_position"] = position
        self._state["announcement_playback_updated_at"] = (
            now + ANNOUNCEMENT_START_DELAY_SECONDS
            if playback_state == "playing"
            else now
        )
        self._state["announcement_playback_revision"] += 1
        self._state["revision"] += 1

    def _announcement_is_active_locked(self) -> bool:
        return (
            self._state.get("content_type") == "announcement"
            and str(
                self._state.get(
                    "media_kind",
                    "video" if self._state.get("video_url") else "",
                )
            ).casefold() == "video"
            and bool(self._state.get("video_url"))
            and not bool(self._state.get("idle", False))
            and not bool(self._state.get("transparent_blank", False))
        )

    def announcement_play(self) -> bool:
        with self._lock:
            if not self._announcement_is_active_locked():
                return False
            position = self._announcement_position_locked()
            duration = max(0.0, float(self._state.get("announcement_duration", 0.0)))
            if duration > 0 and position >= duration - 0.05:
                position = 0.0
            self._state["announcement_resume_after_idle"] = False
            self._set_announcement_playback_locked("playing", position)
            return True

    def announcement_pause(self) -> bool:
        with self._lock:
            if not self._announcement_is_active_locked():
                return False
            self._state["announcement_resume_after_idle"] = False
            self._set_announcement_playback_locked("paused")
            return True

    def announcement_restart(self) -> bool:
        with self._lock:
            if not self._announcement_is_active_locked():
                return False
            self._state["announcement_resume_after_idle"] = False
            self._set_announcement_playback_locked("playing", 0.0)
            return True

    def announcement_stop(self) -> bool:
        with self._lock:
            if self._state.get("content_type") != "announcement":
                return False
            self._state["announcement_resume_after_idle"] = False
            self._set_announcement_playback_locked("stopped", 0.0)
            return True

    def announcement_seek(self, position: float) -> bool:
        with self._lock:
            if not self._announcement_is_active_locked():
                return False
            playback_state = str(self._state.get("announcement_playback_state", "paused"))
            if playback_state == "ended":
                playback_state = "paused"
            self._set_announcement_playback_locked(playback_state, float(position))
            return True

    def report_announcement_metadata(self, playback_revision: int, duration: float) -> bool:
        with self._lock:
            if self._state.get("content_type") != "announcement":
                return False
            if int(playback_revision) != int(self._state.get("announcement_playback_revision", -1)):
                return False
            duration = max(0.0, float(duration))
            if duration <= 0:
                return False
            if abs(duration - float(self._state.get("announcement_duration", 0.0))) < 0.01:
                return True
            self._state["announcement_duration"] = duration
            self._state["revision"] += 1
            return True

    def mark_announcement_ended(self, playback_revision: int, position: float = 0.0) -> bool:
        with self._lock:
            if self._state.get("content_type") != "announcement" or bool(self._state.get("video_loop", False)):
                return False
            if int(playback_revision) != int(self._state.get("announcement_playback_revision", -1)):
                return False
            duration = max(0.0, float(self._state.get("announcement_duration", 0.0)))
            final_position = duration if duration > 0 else max(0.0, float(position))
            self._state["announcement_resume_after_idle"] = False
            self._set_announcement_playback_locked("ended", final_position)
            return True

    def is_idle(self) -> bool:
        with self._lock:
            return bool(self._state["idle"])

    def current_content_type(self) -> str:
        with self._lock:
            return str(self._state["content_type"])

    def _set_output_transition_locked(
        self,
        output_transition: str = "",
        output_transition_duration: int = 0,
        *,
        output_transition_output_enabled: bool = True,
    ) -> None:
        """Record one CRS visual transition for the next content revision.

        Cut/none intentionally do not advance the transition revision; the
        renderer will simply swap to the new content revision. Timed CRS
        transitions advance the revision so browser/local renderers can animate
        the outgoing scene before revealing the incoming state.
        """

        transition_kind = str(output_transition or "").strip().casefold()
        if transition_kind and transition_kind not in {"none", "cut"}:
            try:
                transition_duration = int(output_transition_duration)
            except (TypeError, ValueError):
                transition_duration = 1500
            self._state["output_transition_kind"] = transition_kind
            self._state["output_transition_duration"] = max(
                50, min(20_000, transition_duration)
            )
            self._state["output_transition_output_enabled"] = bool(
                output_transition_output_enabled
            )
            self._state["output_transition_revision"] += 1
        else:
            self._state["output_transition_kind"] = "none"
            self._state["output_transition_duration"] = 0
            self._state["output_transition_output_enabled"] = True

    def show(
        self,
        item: dict,
        *_legacy_args,
        output_transition: str = "",
        output_transition_duration: int = 0,
        output_transition_output_enabled: bool = True,
        **_legacy_kwargs,
    ) -> None:
        with self._lock:
            content_type = str(item.get("type", "bible"))
            transparent_blank = content_type == "transparent_blank" or bool(
                item.get("transparent_blank", False)
            )
            video_url = str(item.get("video_url", ""))
            media_kind = str(
                item.get("media_kind", "video" if video_url else "")
            ).strip().casefold()
            image_url = str(item.get("image_url", ""))
            html_url = str(item.get("html_url", ""))
            media_url = str(item.get("media_url", video_url or image_url or html_url))

            html_audio_allowed = (
                media_kind == "html"
                and bool(
                    item.get(
                        "html_audio_allowed",
                        False,
                    )
                )
            )
            audio_settings_active = (
                media_kind == "video"
                or html_audio_allowed
            )

            output_volume = _bounded_video_volume(item.get("video_output_volume", 100))
            self._state.update(
                {
                    "idle": False,
                    "blank": False,
                    "transparent_blank": transparent_blank,
                    "content_type": content_type,
                    "reference": item.get("reference", ""),
                    "translation": item.get("translation", ""),
                    "direction": str(item.get("direction", "ltr")),
                    "hymn_title": str(
                        item.get("hymn_title", item.get("reference", ""))
                    ),
                    "hymn_number": str(item.get("hymn_number", "")),
                    "hymn_number_label": str(
                        item.get("hymn_number_label", "")
                    ),
                    "hymn_title_page_mode": str(
                        item.get("hymn_title_page_mode", "none") or "none"
                    ),
                    "verses": copy.deepcopy(item.get("verses", [])),
                    "parallel_translation": str(item.get("parallel_translation", "")),
                    "parallel_reference": str(item.get("parallel_reference", "")),
                    "parallel_direction": str(item.get("parallel_direction", "ltr")),
                    "parallel_verses": copy.deepcopy(item.get("parallel_verses", [])),
                    "media_kind": media_kind,
                    "media_url": media_url,
                    "image_url": image_url,
                    "html_url": html_url,
                    "html_remember_last_view": item.get("html_remember_last_view") is True,
                    "html_view_key": str(item.get("html_view_key", "")) if media_kind == "html" else "",
                    "html_view_schema": str(item.get("html_view_schema", "")) if media_kind == "html" else "",
                    "html_audio_allowed": html_audio_allowed,
                    "media_fit": str(item.get("media_fit", "contain")),
                    "video_url": video_url,
                    "video_loop": bool(item.get("video_loop", False))
                    if media_kind == "video"
                    else False,
                    "video_muted": bool(self._state["media_mute_locked"])
                    or (bool(item.get("video_muted", False)) if audio_settings_active else False),

                    "video_output_volume": output_volume
                    if audio_settings_active
                    else 100,

                    "scroll_top": 0,
                    "navigation_home_index": max(
                        0,
                        min(
                            int(item.get("navigation_home_index", 0) or 0),
                            max(0, len(item.get("verses", [])) - 1),
                        ),
                    ),
                    "active_verse_index": max(
                        0,
                        min(
                            int(
                                item.get(
                                    "initial_active_verse_index",
                                    item.get("navigation_home_index", 0),
                                )
                                or 0
                            ),
                            max(0, len(item.get("verses", [])) - 1),
                        ),
                    ),
                    "announcement_duration": 0.0,
                    "announcement_resume_after_idle": False,
                    "announcement_resume_after_transparent": False,
                }
            )
            self._align_parallel_locked(item)
            self._text_last_tick = time.monotonic()
            self._text_elapsed = 0.0
            if content_type == "text":
                fields = text_display_fields(item)
                if fields["text_reveal"] != "all":
                    try:
                        fields["text_visible_steps"] = max(0, min(fields["text_step_count"],
                            int(item.get("_runtime_text_visible_steps", 0) if item.get("text_remember_position") is True else 0)))
                    except (TypeError, ValueError, OverflowError):
                        pass
                self._state.update(fields)
                self._state["text_occurrence_id"] = str(item.get("queue_occurrence_id", ""))
                self._state["scroll_mode"] = "verse_by_verse"
            else:
                for key in ("text_content_key", "text_rows", "text_step_count", "text_visible_steps", "text_occurrence_id", "text_reveal", "text_interval"):
                    self._state.pop(key, None)
            if content_type == "announcement" and media_kind == "video" and video_url and not transparent_blank:
                self._set_announcement_playback_locked("playing", 0.0)
            else:
                self._set_announcement_playback_locked("stopped", 0.0)

            self._set_output_transition_locked(
                output_transition,
                output_transition_duration,
                output_transition_output_enabled=output_transition_output_enabled,
            )
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def _tick_text_locked(self):
        now = time.monotonic()
        delta = max(0.0, now - self._text_last_tick)
        self._text_last_tick = now
        state = self._state
        if (state.get("content_type") != "text" or state.get("text_reveal") != "automatic"
                or state.get("idle") or state.get("blank") or state.get("transparent_blank")
                or not state.get("overlay_visible", True)):
            return
        self._text_elapsed += delta
        interval = float(state.get("text_interval", 5))
        count = int(self._text_elapsed // interval)
        if count:
            self._text_elapsed %= interval
            visible = min(state["text_step_count"], state["text_visible_steps"] + count)
            if visible != state["text_visible_steps"]:
                state["text_visible_steps"] = visible
                state["revision"] += 1

    def step_text(self, direction: int) -> bool:
        with self._lock:
            if (self._state.get("content_type") != "text" or self._state.get("idle")
                    or self._state.get("text_reveal") != "cue"):
                return False
            previous = self._state["text_visible_steps"]
            visible = max(0, min(self._state["text_step_count"], previous + (1 if direction > 0 else -1)))
            if visible == previous:
                return False
            self._state["text_visible_steps"] = visible
            self._state["revision"] += 1
            return True

    def restart_text(self) -> bool:
        with self._lock:
            if self._state.get("content_type") != "text" or self._state.get("idle"):
                return False
            self._state["text_visible_steps"] = (self._state["text_step_count"]
                if self._state.get("text_reveal") == "all" else 0)
            self._text_elapsed = 0.0
            self._text_last_tick = time.monotonic()
            self._state["revision"] += 1
            return True

    def _active_parallel_groups_locked(self) -> list:
        return self._state["parallel_groups"] if self._state["parallel_enabled"] else []

    def _align_parallel_locked(self, item: dict) -> None:
        state = self._state
        primary, secondary = state["verses"], state["parallel_verses"]
        has_secondary = bool(secondary) or (state["parallel_enabled"] and bool(state["parallel_translation"]))
        groups = (align_bible_rows(primary, secondary)
                  if state["content_type"] == "bible" and primary and has_secondary else [])
        state["parallel_groups"] = groups
        focus = group_for_record(groups, "primary", state["active_verse_index"])
        marked = item.get("initial_active_parallel_verse")
        if isinstance(marked, (list, tuple)) and len(marked) == 3 and marked[0] == state["parallel_translation"]:
            index = verse_index(secondary, marked[1:])
            if index is not None:
                focus = group_for_record(groups, "secondary", index)
                if focus is not None and groups[focus]["primary"]:
                    state["active_verse_index"] = groups[focus]["primary"][0]
        state["parallel_focus_index"] = focus if focus is not None else 0

    def _set_parallel_enabled_locked(self, enabled: bool) -> None:
        if enabled and not self._state["parallel_enabled"]:
            self._state["parallel_focus_index"] = (
                group_for_record(self._state["parallel_groups"], "primary", self._state["active_verse_index"]) or 0
            )
        self._state["parallel_enabled"] = enabled

    def _move_scripture_focus_locked(self, direction: int, *, publish_content: bool) -> bool:
        groups = self._active_parallel_groups_locked()
        focus_key = "parallel_focus_index" if groups else "active_verse_index"
        target = self._state[focus_key] + (1 if direction > 0 else -1)
        count = len(groups or self._state.get("verses", []))
        if not 0 <= target < count:
            return False
        if groups:
            self._state["parallel_focus_index"] = target
            primary = groups[target]["primary"]
            if primary:
                self._state["active_verse_index"] = primary[0]
        else:
            self._state["active_verse_index"] = target
        self._advance_focus_revision_locked(publish_content)
        return True

    def _select_primary_focus_locked(self, index: int, *, publish_content: bool) -> bool:
        current = self._state["active_verse_index"]
        groups = self._active_parallel_groups_locked()
        group_index = group_for_record(groups, "primary", index)
        same_group = group_index is None or group_index == self._state["parallel_focus_index"]
        if index == current and same_group:
            return False
        self._state["active_verse_index"] = index
        if group_index is not None:
            self._state["parallel_focus_index"] = group_index
        self._advance_focus_revision_locked(publish_content)
        return True

    def _advance_focus_revision_locked(self, publish_content: bool) -> None:
        self._state["scroll_top"] = 0
        if publish_content:
            self._state["content_revision"] += 1
        self._state["revision"] += 1

    def set_scroll_mode(self, mode: str) -> None:
        if mode not in VALID_SCROLL_MODES:
            raise ValueError(f"Unsupported scroll mode: {mode}")
        with self._lock:
            if self._state["scroll_mode"] == mode:
                return
            self._state["scroll_mode"] = mode
            self._state["scroll_top"] = 0
            verses = self._state.get("verses", [])
            home = int(self._state.get("navigation_home_index", 0) or 0)
            primary_home = max(0, min(home, max(0, len(verses) - 1)))
            self._state["active_verse_index"] = primary_home
            self._state["parallel_focus_index"] = (
                group_for_record(self._state["parallel_groups"], "primary", primary_home) or 0
            )
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_context_opacity(self, percent: int) -> None:
        try:
            value = max(10, min(100, int(percent)))
        except (TypeError, ValueError):
            value = 35
        with self._lock:
            if int(self._state.get("context_opacity", 35)) == value:
                return
            self._state["context_opacity"] = value
            self._state["revision"] += 1

    def return_to_navigation_home(self) -> bool:
        """Return the active text scene to its planned starting position."""
        with self._lock:
            if self._state.get("content_type") == "text":
                return self.restart_text()
            if self._state["idle"]:
                return False
            verses = self._state.get("verses", [])
            if not verses:
                return False
            target = max(
                0,
                min(
                    int(self._state.get("navigation_home_index", 0) or 0),
                    len(verses) - 1,
                ),
            )
            return self._select_primary_focus_locked(
                target, publish_content=self._state["scroll_mode"] == "verse_by_verse",
            )

    def step_continuous_focus(self, direction: int) -> bool:
        """Move the semantic focus verse/section used by Continuous mode.

        Continuous mode keeps the whole passage available for context, but all
        renderers follow this shared logical section instead of attempting to
        synchronize incompatible pixel geometries.  This is intentionally a
        lightweight state change (``revision`` only): moving the focus should
        not be treated as new output content or start a scene transition.
        """
        with self._lock:
            if self._state.get("content_type") == "text":
                return self.step_text(direction)
            if self._state["idle"] or self._state["scroll_mode"] != "continuous":
                return False
            return self._move_scripture_focus_locked(direction, publish_content=False)

    def set_continuous_focus_index(self, index: int) -> bool:
        """Select the Continuous-mode focus without crossing the active item."""
        with self._lock:
            if self._state["idle"] or self._state["scroll_mode"] != "continuous":
                return False
            verses = self._state.get("verses", [])
            if not verses:
                return False
            target = max(0, min(int(index), len(verses) - 1))
            return self._select_primary_focus_locked(target, publish_content=False)

    def step_verse(self, direction: int) -> bool:
        with self._lock:
            if self._state.get("content_type") == "text":
                return self.step_text(direction)
            if self._state["idle"] or self._state["scroll_mode"] != "verse_by_verse":
                return False
            return self._move_scripture_focus_locked(direction, publish_content=True)

    def set_active_verse_index(self, index: int) -> bool:
        """Select a verse/section inside the active item without crossing its boundary."""
        with self._lock:
            if self._state["idle"] or self._state["scroll_mode"] != "verse_by_verse":
                return False
            verses = self._state.get("verses", [])
            if not verses:
                return False
            target = max(0, min(int(index), len(verses) - 1))
            return self._select_primary_focus_locked(target, publish_content=True)

    def set_blank(self, blank: bool = True) -> None:
        with self._lock:
            self._tick_text_locked()
            self._state["blank"] = bool(blank)
            self._state["revision"] += 1

    def set_transparent_blank(
        self,
        enabled: bool = True,
        *,
        output_transition: str = "",
        output_transition_duration: int = 0,
    ) -> None:
        with self._lock:
            self._tick_text_locked()
            enabled = bool(enabled)
            if self._state.get("transparent_blank", False) == enabled:
                return
            self._set_output_transition_locked(
                output_transition, output_transition_duration
            )
            if self._state.get("content_type") == "announcement" and self._state.get("media_kind") == "video":
                if enabled:
                    was_playing = self._state.get("announcement_playback_state") == "playing"
                    self._state["announcement_resume_after_transparent"] = was_playing
                    if was_playing:
                        self._set_announcement_playback_locked("paused")
                elif bool(self._state.get("announcement_resume_after_transparent", False)) and self._state.get("video_url"):
                    self._set_announcement_playback_locked("playing")
                    self._state["announcement_resume_after_transparent"] = False
            self._state["transparent_blank"] = enabled
            self._state["idle"] = False
            self._state["blank"] = False
            self._state["scroll_top"] = 0
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_temporary_scene(
        self,
        *,
        idle: bool = False,
        transparent_blank: bool = False,
        idle_title: str | None = None,
        idle_subtitle: str | None = None,
        idle_logo_url: str | None = None,
        idle_layout: str | None = None,
        idle_image_fit: str | None = None,
        idle_show_title: bool | None = None,
        idle_show_subtitle: bool | None = None,
        output_transition: str = "",
        output_transition_duration: int = 0,
        output_transition_output_enabled: bool = True,
    ) -> None:
        """Atomically switch the temporary Presentation scene.

        Quick Actions use Idle and Transparent Blank as temporary utility states.
        Updating both visibility flags in one state mutation avoids an
        intermediate content revision (for example Transparent -> normal ->
        Idle) and gives the outgoing CRS transition one deterministic take.
        """

        final_idle = bool(idle)
        final_transparent = bool(transparent_blank) and not final_idle
        if idle_layout is not None and idle_layout not in VALID_IDLE_LAYOUTS:
            raise ValueError(f"Unsupported idle layout: {idle_layout}")
        if idle_image_fit is not None and idle_image_fit not in VALID_IDLE_FITS:
            raise ValueError(f"Unsupported idle image fit: {idle_image_fit}")

        with self._lock:
            self._tick_text_locked()
            previous_idle = bool(self._state.get("idle", False))
            previous_transparent = bool(
                self._state.get("transparent_blank", False)
            )
            state_changed = (
                previous_idle != final_idle
                or previous_transparent != final_transparent
            )

            config_updates: dict[str, object] = {}
            if idle_title is not None:
                config_updates["idle_title"] = str(idle_title)
            if idle_subtitle is not None:
                config_updates["idle_subtitle"] = str(idle_subtitle)
            if idle_logo_url is not None:
                config_updates["idle_logo_url"] = str(idle_logo_url)
            if idle_layout is not None:
                config_updates["idle_layout"] = str(idle_layout)
            if idle_image_fit is not None:
                config_updates["idle_image_fit"] = str(idle_image_fit)
            if idle_show_title is not None:
                config_updates["idle_show_title"] = bool(idle_show_title)
            if idle_show_subtitle is not None:
                config_updates["idle_show_subtitle"] = bool(
                    idle_show_subtitle
                )
            config_changed = any(
                self._state.get(key) != value
                for key, value in config_updates.items()
            )
            if not state_changed and not config_changed:
                return

            is_video = (
                self._state.get("content_type") == "announcement"
                and self._state.get("media_kind") == "video"
            )
            previous_hidden = previous_idle or previous_transparent
            final_hidden = final_idle or final_transparent
            if is_video:
                if not previous_hidden and final_hidden:
                    was_playing = (
                        self._state.get("announcement_playback_state")
                        == "playing"
                    )
                    if final_idle:
                        self._state["announcement_resume_after_idle"] = was_playing
                        self._state[
                            "announcement_resume_after_transparent"
                        ] = False
                    else:
                        self._state[
                            "announcement_resume_after_transparent"
                        ] = was_playing
                        self._state["announcement_resume_after_idle"] = False
                    if was_playing:
                        self._set_announcement_playback_locked("paused")
                elif previous_hidden and not final_hidden:
                    should_resume = bool(
                        (
                            previous_idle
                            and self._state.get(
                                "announcement_resume_after_idle", False
                            )
                        )
                        or (
                            previous_transparent
                            and self._state.get(
                                "announcement_resume_after_transparent", False
                            )
                        )
                    )
                    if should_resume and self._state.get("video_url"):
                        self._set_announcement_playback_locked("playing")
                    self._state["announcement_resume_after_idle"] = False
                    self._state[
                        "announcement_resume_after_transparent"
                    ] = False
                elif previous_hidden and final_hidden and state_changed:
                    resume_later = bool(
                        (
                            previous_idle
                            and self._state.get(
                                "announcement_resume_after_idle", False
                            )
                        )
                        or (
                            previous_transparent
                            and self._state.get(
                                "announcement_resume_after_transparent", False
                            )
                        )
                    )
                    self._state["announcement_resume_after_idle"] = (
                        resume_later if final_idle else False
                    )
                    self._state[
                        "announcement_resume_after_transparent"
                    ] = resume_later if final_transparent else False

            if config_updates:
                self._state.update(config_updates)
            if state_changed:
                self._set_output_transition_locked(
                    output_transition,
                    output_transition_duration,
                    output_transition_output_enabled=output_transition_output_enabled,
                )
            self._state["idle"] = final_idle
            self._state["transparent_blank"] = final_transparent
            self._state["blank"] = False
            self._state["scroll_top"] = 0
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_overlay_visible(self, visible: bool) -> None:
        with self._lock:
            self._tick_text_locked()
            self._state["overlay_visible"] = bool(visible)
            self._state["revision"] += 1

    def set_display_options(self, text_theme: str, frame_when_hidden: bool) -> None:
        if text_theme not in VALID_TEXT_THEMES:
            raise ValueError(f"Unsupported text theme: {text_theme}")
        with self._lock:
            self._state["text_theme"] = text_theme
            self._state["frame_when_overlay_hidden"] = bool(frame_when_hidden)
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_presentation_matte(self, matte: str) -> None:
        if matte not in VALID_PRESENTATION_MATTES:
            raise ValueError(f"Unsupported presentation matte: {matte}")
        with self._lock:
            if self._state["presentation_matte"] == matte:
                return
            self._state["presentation_matte"] = matte
            self._state["revision"] += 1

    def set_presentation_transparent_blank(
        self,
        mode: str,
        image_url: str = "",
        image_fit: str = "contain",
    ) -> None:
        mode = str(mode).strip().casefold()
        if mode not in VALID_PRESENTATION_TRANSPARENT_BLANK_MODES:
            raise ValueError(f"Unsupported Presentation Transparent Blank mode: {mode}")
        image_fit = str(image_fit).strip().casefold()
        if image_fit not in VALID_IDLE_FITS:
            raise ValueError(f"Unsupported Presentation Transparent Blank image fit: {image_fit}")
        with self._lock:
            changed = False
            values = {
                "presentation_transparent_blank_mode": mode,
                "presentation_transparent_blank_image_url": str(image_url).strip(),
                "presentation_transparent_blank_image_fit": image_fit,
            }
            for key, value in values.items():
                if self._state.get(key) != value:
                    self._state[key] = value
                    changed = True
            if changed:
                self._state["content_revision"] += 1
                self._state["revision"] += 1

    def set_presentation_aspect_ratio(self, aspect_ratio: str) -> None:
        value = str(aspect_ratio)
        if value not in {"16:9", "4:3"}:
            raise ValueError(f"Unsupported presentation aspect ratio: {value}")
        with self._lock:
            if self._state["presentation_aspect_ratio"] == value:
                return
            self._state["presentation_aspect_ratio"] = value
            self._state["revision"] += 1

    def set_presentation_appearance(
        self,
        appearance: dict,
        background: dict,
        card: dict,
        *,
        background_image_url: str = "",
        card_image_url: str = "",
    ) -> None:
        appearance = normalize_presentation_appearance(appearance)
        card_mode = str(appearance.get("card_mode", "follow"))
        if card_mode not in {"follow", "fixed"}:
            card_mode = "follow"
        background_mode = str(appearance.get("background_mode", "follow"))
        if background_mode not in {"follow", "fixed"}:
            background_mode = "follow"
        card_source = str(appearance.get("card_source", "component")).casefold()
        if card_source not in {"component", "image"}:
            card_source = "component"
        background_source = str(appearance.get("background_source", "component")).casefold()
        if background_source not in {"component", "image"}:
            background_source = "component"
        motion_mode = str(appearance.get("background_motion_mode", "scroll"))
        if motion_mode not in VALID_MOTION_MODES:
            motion_mode = "scroll"
        motion_direction = str(appearance.get("background_motion_direction", "right_to_left"))
        if motion_direction not in VALID_MOTION_DIRECTIONS:
            motion_direction = "right_to_left"
        with self._lock:
            self._state.update({
                "presentation_scroll_mode": appearance["scroll_mode"],
                "presentation_context_opacity": appearance["context_opacity"],
                "presentation_card_mode": card_mode,
                "presentation_card_size": (
                    str(appearance.get("card_size", "large"))
                    if appearance.get("card_size") in {"large", "fullscreen"} else "large"
                ),
                "presentation_card_id": str(card.get("id", "plain_panel")),
                "presentation_card_blur": max(0, min(100, int(appearance.get("card_blur", 50)))),
                "presentation_card_frost": max(0, min(100, int(appearance.get("card_frost", 20)))),
                "presentation_card_ice_coverage": max(0, min(100, int(appearance.get("card_ice_coverage", 50)))),
                "presentation_card_source": card_source,
                "presentation_card_image_fit": normalize_scene_image_fit(appearance.get("card_image_fit"), allow_contain=False),
                "presentation_card_image_url": (
                    str(card_image_url) if card_source == "image" else ""
                ),
                "presentation_card_stylesheet_url": str(card.get("stylesheet_url", "")),
                "presentation_card_fragment_url": str(card.get("fragment_url", "")),
                "presentation_card_script_url": str(card.get("script_url", "")),
                "presentation_background_mode": background_mode,
                "presentation_background_id": str(background.get("id", "gradient")),
                "presentation_background_source": background_source,
                "presentation_background_image_fit": normalize_scene_image_fit(appearance.get("background_image_fit")),
                "presentation_background_image_url": (
                    str(background_image_url) if background_source == "image" else ""
                ),
                "presentation_background_stylesheet_url": str(background.get("stylesheet_url", "")),
                "presentation_background_fragment_url": str(background.get("fragment_url", "")),
                "presentation_background_script_url": str(background.get("script_url", "")),
                "presentation_background_capabilities": (
                    {}
                    if background_source == "image"
                    else copy.deepcopy(background.get("capabilities", {}))
                ),
                "presentation_background_gradient_phase": normalize_gradient_phase(appearance.get("background_gradient_phase", 0)),
                "presentation_background_animate": bool(appearance.get("background_animate", True)),
                "presentation_background_motion_mode": motion_mode,
                "presentation_background_motion_direction": motion_direction,
                "presentation_background_motion_angle": max(0, min(45, int(appearance.get("background_motion_angle", 15)))),
                "presentation_background_motion_slant": "right" if appearance.get("background_motion_slant") == "right" else "left",
                "presentation_background_motion_speed": max(1, min(100, int(appearance.get("background_motion_speed", 25)))),
                "presentation_background_motion_travel": max(1, min(100, int(appearance.get("background_motion_travel", 50)))),
                "presentation_background_reduced_motion": bool(appearance.get("background_reduced_motion", False)),
                "presentation_background_intensity": max(0, min(100, int(appearance.get("background_intensity", 45)))),
                "presentation_background_flare_intensity": max(0, min(100, int(appearance.get("background_flare_intensity", 60)))),
                "presentation_background_rotation": max(0, min(100, int(appearance.get("background_rotation", 0)))),
                "presentation_background_opening_size": max(0, min(100, int(appearance.get("background_opening_size", 60)))),
                **{"presentation_background_" + key: value for key, value in normalize_background_color({
                    "color_mode": appearance.get("background_color_mode"),
                    "custom_color": appearance.get("background_custom_color"),
                }).items()},
                **{"presentation_" + key: value for key, value in gradient_style_fields(appearance).items()},
                "presentation_background_auto_dim": bool(appearance.get("background_auto_dim", True)),
                "presentation_background_dim_strength": max(0, min(80, int(appearance.get("background_dim_strength", 18)))),
            })
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_church_theme(self, theme: dict) -> None:
        normalized = normalize_theme(theme)
        with self._lock:
            self._state["church_theme"] = normalized
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_idle_theme(self, theme: dict) -> None:
        normalized = normalize_theme(theme)
        with self._lock:
            if self._state.get("idle_theme") == normalized:
                return
            self._state["idle_theme"] = normalized
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_presentation_theme(self, theme: dict, *, follow_scene: bool = False) -> None:
        normalized = normalize_theme(theme)
        with self._lock:
            self._state["presentation_theme_mode"] = "follow" if follow_scene else "fixed"
            self._state["presentation_theme"] = normalized
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_parallel_visible(self, visible: bool) -> None:
        with self._lock:
            visible = bool(visible)
            if self._state["parallel_enabled"] == visible:
                return
            self._set_parallel_enabled_locked(visible)
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_parallel_options(self, enabled: bool, translation: str, layout: str) -> None:
        if layout not in VALID_PARALLEL_LAYOUTS:
            raise ValueError(f"Unsupported parallel layout: {layout}")
        with self._lock:
            self._set_parallel_enabled_locked(bool(enabled))
            self._state["parallel_translation"] = str(translation)
            self._state["parallel_layout"] = layout
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_layout_options(
        self,
        text_layout: str,
        content_anchor: str,
        text_alignment: str,
        presentation_mode: str,
        presentation_background: str = "scene",
    ) -> None:
        if text_layout not in VALID_TEXT_LAYOUTS:
            raise ValueError(f"Unsupported text layout: {text_layout}")
        if content_anchor not in VALID_CONTENT_ANCHORS:
            raise ValueError(f"Unsupported content anchor: {content_anchor}")
        if text_alignment not in VALID_TEXT_ALIGNMENTS:
            raise ValueError(f"Unsupported text alignment: {text_alignment}")
        if presentation_mode not in VALID_PRESENTATION_MODES:
            raise ValueError(f"Unsupported presentation mode: {presentation_mode}")
        if presentation_background not in VALID_PRESENTATION_BACKGROUNDS:
            raise ValueError(f"Unsupported presentation background: {presentation_background}")
        with self._lock:
            self._state["text_layout"] = text_layout
            self._state["content_anchor"] = content_anchor
            self._state["text_alignment"] = text_alignment
            self._state["presentation_mode"] = presentation_mode
            self._state["presentation_background"] = presentation_background
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def repair_removed_scene_components(self, replacements: dict[str, dict[str, dict]],
                                        presentation_replacements: dict | None = None) -> bool:
        """Repair only deleted decoration references, preserving live playback/layout."""
        changed = False
        with self._lock:
            for prefix in ("", "presentation_"):
                for role in ("background", "card"):
                    choices = presentation_replacements if prefix and presentation_replacements is not None else replacements
                    component = choices.get(role, {}).get(self._state.get(f"{prefix}{role}_id"))
                    if component is None:
                        continue
                    updates = {f"{prefix}{role}_id": str(component["id"])}
                    if self._state.get(f"{prefix}{role}_source", "component") == "component":
                        updates.update({f"{prefix}{key}": copy.deepcopy(value)
                                        for key, value in component.get("fallback_style", {}).items()})
                    for asset in ("stylesheet", "fragment", "script"):
                        updates[f"{prefix}{role}_{asset}_url"] = str(component.get(f"{asset}_url", ""))
                    if role == "background":
                        updates[f"{prefix}background_capabilities"] = (
                            {} if self._state.get(f"{prefix}background_source") == "image"
                            else copy.deepcopy(component.get("capabilities", {}))
                        )
                    if any(self._state.get(key) != value for key, value in updates.items()):
                        self._state.update(updates)
                        changed = True
            if changed:
                # Decoration refresh must not restart media or change verse position.
                self._state["revision"] += 1
        return changed

    def set_scene_style(self, style: dict, background: dict, card: dict) -> None:
        position = str(style.get("card_position", "center"))
        if position not in {"top", "bottom", "left", "right", "center"}:
            position = "center"
        card_size = str(style.get("card_size", "automatic"))
        if card_size not in {"automatic", "small", "medium", "large", "custom", "auto_height", "auto_width"}:
            card_size = "automatic"
        anchor = str(style.get("content_anchor", "center"))
        if anchor not in {"top", "center", "bottom"}:
            anchor = "center"
        alignment = str(style.get("text_alignment", "left"))
        if alignment not in {"left", "center", "right"}:
            alignment = "left"
        motion_mode = str(style.get("background_motion_mode", "scroll"))
        if motion_mode not in VALID_MOTION_MODES:
            motion_mode = "scroll"
        motion_direction = str(style.get("background_motion_direction", "right_to_left"))
        if motion_direction not in VALID_MOTION_DIRECTIONS:
            motion_direction = "right_to_left"
        video_mode = str(style.get("video_mode", "fullscreen"))
        if video_mode not in {"fullscreen", "framed"}:
            video_mode = "fullscreen"
        video_fit = str(style.get("video_fit", "contain"))
        if video_fit not in {"contain", "cover", "stretch"}:
            video_fit = "contain"
        is_media_style = "video_mode" in style or "video_fit" in style
        media_aspect_ratio = "16:9" if is_media_style else str(
            style.get("media_aspect_ratio", "16:9")
        )
        with self._lock:
            self._gradient_timeline.sample(self._state, time.time())
            self._state.update({
                "text_layout": f"text_{position}" if position != "center" else "center",
                "card_position": position,
                "card_size": card_size,
                "card_auto_height_sample": copy.deepcopy(style.get("card_auto_height_sample", {})),
                "card_auto_height_manual": True,
                "card_auto_height_calculate": False,
                "card_auto_height_overflow": bool(style.get("card_auto_width_overflow" if card_size == "auto_width" else "card_auto_height_overflow", False)),
                "card_width": max(20, min(100, int(style.get("card_width", 75)))),
                "card_height": max(
                    35 if not is_media_style and position in {"top", "bottom"} else 15,
                    min(100, int(style.get("card_height", 70))),
                ),
                "card_fill_edge": not is_media_style and bool(style.get("card_fill_edge", False)) and position != "center",
                "content_anchor": anchor,
                "text_alignment": alignment,
                "font_size": max(24, min(84, int(style.get("font_size", 50)))),
                "line_spacing": max(100, min(180, int(style.get("line_spacing", 132)))),
                "background_id": str(background.get("id", "transparent")),
                "background_source": str(style.get("background_source", "component")),
                "background_image_url": str(style.get("background_image_url", "")),
                "background_image_fit": normalize_scene_image_fit(style.get("background_image_fit")),
                "background_stylesheet_url": str(background.get("stylesheet_url", "")),
                "background_fragment_url": str(background.get("fragment_url", "")),
                "background_script_url": str(background.get("script_url", "")),
                "background_capabilities": copy.deepcopy(background.get("capabilities", {})),
                "card_id": str(card.get("id", "plain_panel")),
                "card_blur": max(0, min(100, int(style.get("card_blur", 50)))),
                "card_frost": max(0, min(100, int(style.get("card_frost", 20)))),
                "card_ice_coverage": max(0, min(100, int(style.get("card_ice_coverage", 50)))),
                "card_source": str(style.get("card_source", "component")),
                "card_adaptive_color": style.get("card_adaptive_color") is True,
                "card_image_url": str(style.get("card_image_url", "")),
                "card_image_fit": normalize_scene_image_fit(style.get("card_image_fit"), allow_contain=False),
                "card_stylesheet_url": str(card.get("stylesheet_url", "")),
                "card_fragment_url": str(card.get("fragment_url", "")),
                "card_script_url": str(card.get("script_url", "")),
                "background_gradient_phase": normalize_gradient_phase(style.get(
                    "background_gradient_phase", self._gradient_timeline.phase
                    if not style.get("background_animate", False)
                    else self._state.get("background_gradient_phase", 0))),
                "background_animate": bool(style.get("background_animate", False)),
                "background_motion_mode": motion_mode,
                "background_motion_direction": motion_direction,
                "background_motion_angle": max(0, min(45, int(style.get("background_motion_angle", 0)))),
                "background_motion_slant": "right" if style.get("background_motion_slant") == "right" else "left",
                "background_motion_speed": max(1, min(100, int(style.get("background_motion_speed", 35)))),
                "background_motion_travel": max(1, min(100, int(style.get("background_motion_travel", 50)))),
                "background_reduced_motion": bool(style.get("background_reduced_motion", False)),
                "background_intensity": max(0, min(100, int(style.get("background_intensity", 50)))),
                "background_flare_intensity": max(0, min(100, int(style.get("background_flare_intensity", 60)))),
                "background_rotation": max(0, min(100, int(style.get("background_rotation", 0)))),
                "background_opening_size": max(0, min(100, int(style.get("background_opening_size", 60)))),
                **{"background_" + key: value for key, value in normalize_background_color({
                    "color_mode": style.get("background_color_mode"),
                    "custom_color": style.get("background_custom_color"),
                }).items()},
                **gradient_style_fields(style),
                "background_auto_dim": bool(style.get("background_auto_dim", True)),
                "background_dim_strength": max(0, min(80, int(style.get("background_dim_strength", 20)))),
                "video_mode": video_mode,
                "video_fit": video_fit,
                "media_aspect_ratio": media_aspect_ratio,
                # Mute and Loop are applied from each queued video item in
                # show(); Scene Styles own only display geometry and fit.
            })
            self._gradient_timeline.sample(self._state, time.time())
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_scene_components(
        self,
        background: dict,
        card: dict,
        animate: bool,
        motion_mode: str,
        motion_direction: str,
        motion_angle: int,
        motion_speed: int,
        motion_travel: int = 50,
        motion_slant: str = "left",
    ) -> None:
        if motion_mode not in VALID_MOTION_MODES:
            motion_mode = "scroll"
        if motion_direction not in VALID_MOTION_DIRECTIONS:
            motion_direction = "right_to_left"
        with self._lock:
            self._gradient_timeline.sample(self._state, time.time())
            self._state.update(
                {
                    "background_id": str(background.get("id", "gradient")),
                    "background_stylesheet_url": str(background.get("stylesheet_url", "")),
                    "background_fragment_url": str(background.get("fragment_url", "")),
                    "background_script_url": str(background.get("script_url", "")),
                    "background_capabilities": copy.deepcopy(background.get("capabilities", {})),
                    "card_id": str(card.get("id", "plain_panel")),
                    "card_stylesheet_url": str(card.get("stylesheet_url", "")),
                    "card_fragment_url": str(card.get("fragment_url", "")),
                    "card_script_url": str(card.get("script_url", "")),
                    "background_animate": bool(animate),
                    "background_motion_mode": motion_mode,
                    "background_motion_direction": motion_direction,
                    "background_motion_angle": max(0, min(45, int(motion_angle))),
                    "background_motion_slant": "right" if motion_slant == "right" else "left",
                    "background_motion_speed": max(1, min(100, int(motion_speed))),
                    "background_motion_travel": max(1, min(100, int(motion_travel))),
                }
            )
            self._gradient_timeline.sample(self._state, time.time())
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_ui_strings(
        self,
        verse_missing_text: str,
        select_passage_text: str,
    ) -> None:
        with self._lock:
            self._state["verse_missing_text"] = str(verse_missing_text)
            verses = self._state.get("verses", [])
            if (
                len(verses) == 1
                and not verses[0].get("book_name")
                and int(verses[0].get("chapter", 0)) == 0
            ):
                verses[0]["text"] = str(select_passage_text)
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_idle_config(
        self,
        title: str,
        subtitle: str,
        logo_url: str,
        _legacy_overlay_profile: str = "",
        layout: str = "logo_with_text",
        image_fit: str = "contain",
        show_title: bool = True,
        show_subtitle: bool = True,
    ) -> None:
        if layout not in VALID_IDLE_LAYOUTS:
            raise ValueError(f"Unsupported idle layout: {layout}")
        if image_fit not in VALID_IDLE_FITS:
            raise ValueError(f"Unsupported idle image fit: {image_fit}")
        with self._lock:
            self._state.update(
                {
                    "idle_title": str(title),
                    "idle_subtitle": str(subtitle),
                    "idle_logo_url": str(logo_url),
                    "idle_layout": layout,
                    "idle_image_fit": image_fit,
                    "idle_show_title": bool(show_title),
                    "idle_show_subtitle": bool(show_subtitle),
                }
            )
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    def set_idle(
        self,
        enabled: bool,
        *,
        output_transition: str = "",
        output_transition_duration: int = 0,
    ) -> None:
        with self._lock:
            self._tick_text_locked()
            enabled = bool(enabled)
            if self._state["idle"] == enabled:
                return
            self._set_output_transition_locked(
                output_transition, output_transition_duration
            )
            if self._state.get("content_type") == "announcement" and self._state.get("media_kind") == "video":
                if enabled:
                    was_playing = self._state.get("announcement_playback_state") == "playing"
                    self._state["announcement_resume_after_idle"] = was_playing
                    if was_playing:
                        self._set_announcement_playback_locked("paused")
                elif (
                    bool(self._state.get("announcement_resume_after_idle", False))
                    and self._state.get("video_url")
                    and not bool(self._state.get("transparent_blank", False))
                ):
                    self._set_announcement_playback_locked("playing")
                    self._state["announcement_resume_after_idle"] = False
            self._state["idle"] = enabled
            self._state["blank"] = False
            self._state["scroll_top"] = 0
            self._state["content_revision"] += 1
            self._state["revision"] += 1

    # Compatibility no-ops retained for old internal callers during the 0.12 transition.
    def set_overlay_profile(self, _profile: str) -> None:
        return

    def set_template(self, _template_id: str, _stylesheet_url: str) -> None:
        return
