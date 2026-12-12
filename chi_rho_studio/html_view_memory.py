"""Session-only memory for the one canonical live HTML document."""

from __future__ import annotations
from collections import OrderedDict
import copy
import json
import time
from PySide6.QtCore import QObject, QUrl
from .html_view_state import normalize_view, _SCHEMA


class HtmlViewMemory(QObject):
    """One canonical live document, bounded final capture, session-only LRU.

    All methods run on the GUI thread. No authoring/thumbnail browser connects
    here. Navigation may wait at most 150 ms for a final read; restore holds
    incoming ready frames for at most one second, then falls back to its starting view.
    """

    def __init__(self, manager):
        super().__init__(manager)
        self.manager = manager
        self.session = manager.session
        self.cache = OrderedDict()
        self.take = None
        self.active = None
        self.pending = None
        self.serial = 0
        self.hold_frames = False
        self._frame_serial = 0
        self._reveal_after = None
        self._reveal_frame_sequence = None
        self._leaving = None
        self._leave_until = 0.0
        self.session.viewStateReady.connect(self._receive)
        self.session.frameReady.connect(self._frame)

    def _ready(self):
        s = self.session
        return (
            getattr(s, "_view_bridge_version", 0) == 1
            and s._current_url
            and not s._suppress_frames
            and not s._reveal_after_load
            and s._first_frame_seen
        )

    def _identity(self):
        return self.session._generation, self.session._current_url

    def before_navigation(self, snapshot, source, revision):
        now = time.monotonic()
        target = (source, revision)
        if target != self.take:
            if (
                self.active
                and self.active["enabled"]
                and self.active["initialized"]
                and self._ready()
                and self.active["identity"] == self._identity()
            ):
                if self._leaving != target:
                    self._leaving = target
                    self._leave_until = now + 0.15
                    self.pending = None
                    self._send("final")
                if self.pending and now < self._leave_until:
                    return False
            self.take = target
            self.pending = None
            self._leaving = None
            self._reveal_after = None
            self._reveal_frame_sequence = None
            key, schema = snapshot.get("html_view_key"), snapshot.get(
                "html_view_schema"
            )
            enabled = (
                bool(source)
                and snapshot.get("html_remember_last_view") is True
                and isinstance(key, str)
                and len(key) == 64
                and isinstance(schema, str)
                and bool(_SCHEMA.fullmatch(schema))
            )
            self.active = (
                {
                    "key": key,
                    "schema": schema,
                    "enabled": enabled,
                    "initialized": False,
                    "identity": None,
                    "document": None,
                    "next_poll": 0.0,
                    "hold_until": None,
                }
                if enabled
                else None
            )
            self.hold_frames = bool(enabled and key in self.cache)
        self.tick()
        return True

    def tick(self):
        active = self.active
        if not active:
            return
        now = time.monotonic()
        matching = self.take == (
            self.manager._live_source,
            self.manager._live_content_revision,
        )
        s = self.session
        frame_ready = (
            s._first_frame_seen and not s._suppress_frames and not s._reveal_after_load
        )
        if matching and not frame_ready and active["identity"] is not None:
            self._reset_document()
        if (
            self.hold_frames
            and matching
            and frame_ready
            and active["hold_until"] is None
        ):
            active["hold_until"] = now + 1.0
        if (
            self.hold_frames
            and active["hold_until"] is not None
            and now >= active["hold_until"]
        ):
            self.pending = None
            active["initialized"] = True
            self._release()
        if self.pending and now > self.pending["deadline"]:
            self.pending = None
            active["initialized"] = True
            active["next_poll"] = now + 0.5
            self._release()
        if (
            self._leaving
            or not self._ready()
            or self.take
            != (self.manager._live_source, self.manager._live_content_revision)
        ):
            return
        identity = self._identity()
        if active["identity"] != identity:
            active.update(
                identity=identity, initialized=False, document=None, next_poll=0.0
            )
            self.pending = None
        if (
            self.pending is None
            and now >= active["next_poll"]
            and self._reveal_after is None
        ):
            self._send("capture" if active["initialized"] else "initial")

    def _send(self, purpose):
        active = self.active
        self.serial = self.serial % 1000000000 + 1
        packet = {
            "request": self.serial,
            "source": bytes(QUrl(self.session._current_url).toEncoded()).decode(
                "ascii"
            ),
            "schema": active["schema"],
        }
        if purpose == "restore":
            packet.update(
                document=active["document"],
                view=copy.deepcopy(self.cache[active["key"]]),
            )
        self.pending = {
            "request": self.serial,
            "identity": self._identity(),
            "take": self.take,
            "purpose": purpose,
            "deadline": time.monotonic() + (0.15 if purpose == "final" else 0.75),
        }
        command = "view-restore " if purpose == "restore" else "view-state "
        self.session.send_command(
            command + json.dumps(packet, ensure_ascii=True, separators=(",", ":"))
        )

    def _receive(self, report):
        pending, active = self.pending, self.active
        if (
            not pending
            or not active
            or pending["identity"] != self._identity()
            or pending["take"] != self.take
            or type(report.get("request")) is not int
            or report["request"] != pending["request"]
            or time.monotonic() > pending["deadline"]
        ):
            return
        self.pending = None
        purpose = pending["purpose"]
        value = report.get("value")
        document = report.get("document")
        try:
            if (
                type(document) is not int
                or document <= 0
                or not isinstance(value, dict)
                or value.get("ok") is not True
                or value.get("schema") != active["schema"]
                or (
                    purpose in {"restore", "final"}
                    and active["document"] is not None
                    and active["document"] != document
                )
            ):
                raise ValueError("Unavailable view state.")
            view = normalize_view(value.get("view"))
        except (ValueError, TypeError, OverflowError):
            if (
                purpose == "initial"
                and self.hold_frames
                and active["hold_until"] is not None
                and time.monotonic() < active["hold_until"]
            ):
                # A package may still be accepting its baked scene-state
                # message. Retry discovery briefly; never restore before it.
                active["next_poll"] = time.monotonic() + 0.1
                return
            active["initialized"] = True
            active["next_poll"] = time.monotonic() + 0.5
            self._release()
            return
        if (
            purpose == "capture"
            and active["document"] is not None
            and active["document"] != document
        ):
            purpose = "initial"
            self.hold_frames = active["key"] in self.cache
            active["hold_until"] = time.monotonic() + 1.0
        active["document"] = document
        if purpose == "initial" and active["key"] in self.cache:
            active["initialized"] = True
            self._send("restore")
            return
        active["initialized"] = True
        self.cache[active["key"]] = view
        self.cache.move_to_end(active["key"])
        while len(self.cache) > 256:
            self.cache.popitem(last=False)
        active["next_poll"] = time.monotonic() + 0.25
        if purpose == "restore":
            self._reveal_after = self._frame_serial
            # The helper requests a fresh paint after restore completes. Its
            # framebuffer fence works whether stdout or that paint reaches Qt
            # first. A static page need not change again to become visible.
            sequence = report.get("after_frame")
            self._reveal_frame_sequence = (
                int(sequence)
                if isinstance(sequence, str)
                and sequence.isascii()
                and sequence.isdecimal()
                and 1 <= len(sequence) <= 20
                and int(sequence) <= 0xFFFFFFFFFFFFFFFF
                and int(sequence) % 2 == 0
                else None
            )
            active["hold_until"] = min(
                active["hold_until"] or time.monotonic() + 1.0, time.monotonic() + 0.25
            )
            if self._restored_frame_ready():
                self._release()

    def _frame(self, _image):
        self._frame_serial += 1
        if (
            self.active
            and self.active["identity"] is not None
            and (
                not self.session._first_frame_seen
                or self.active["identity"] != self._identity()
            )
        ):
            self._reset_document()
        if self._restored_frame_ready():
            self._release()

    def _restored_frame_ready(self):
        if self._reveal_after is None:
            return False
        if self._reveal_frame_sequence is not None:
            return (
                getattr(self.session, "_last_frame_sequence", 0)
                > self._reveal_frame_sequence
            )
        # Compatibility with a helper built before the paint fence was added.
        return self._frame_serial > self._reveal_after

    def _reset_document(self):
        self.pending = None
        self._reveal_after = None
        self._reveal_frame_sequence = None
        self.active.update(
            identity=None,
            initialized=False,
            document=None,
            next_poll=0.0,
            hold_until=None,
        )
        self.hold_frames = self.active["key"] in self.cache

    def _release(self):
        held = self.hold_frames
        self.hold_frames = False
        self._reveal_after = None
        self._reveal_frame_sequence = None
        if held and self.session._first_frame_seen:
            self.manager._custom_first_frame_ready()

    def shutdown(self):
        self.pending = None
        self.active = None
        self._reveal_after = None
        self._reveal_frame_sequence = None
        self.cache.clear()
        self.hold_frames = False
