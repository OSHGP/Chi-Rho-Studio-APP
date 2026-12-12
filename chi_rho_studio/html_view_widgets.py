"""Front occurrence override; the reusable default belongs to a CRS preset."""

from PySide6.QtWidgets import QCheckBox
from .html_view_state import preset_default, view_definition


class HtmlMediaViewDefault(QCheckBox):
    """Standalone baked/Guest HTML preference, saved by Media Details only."""

    def __init__(self, owner):
        super().__init__(
            owner.translator.tr("media.remember_last_view", "Remember Last View"), owner
        )
        self.hide()

    def load(self, record, *, named_controls_visible=False, read_only=False):
        supported = (
            bool(view_definition(record))
            and not isinstance(record.get("crs_scene_manifest"), dict)
            and not named_controls_visible
        )
        self.setVisible(supported)
        self.setChecked(record.get("html_remember_last_view_default") is True)
        self.setEnabled(not read_only)

    def values(self):
        return (
            {"remember_last_view_default": self.isChecked()}
            if not self.isHidden()
            else {}
        )


class HtmlViewChoice(QCheckBox):
    def __init__(self, owner):
        super().__init__(
            owner.i18n.tr("media.remember_last_view", "Remember Last View"), owner
        )
        self.owner = owner
        self.record = None
        self.library = None
        self.scope = "host"
        self.bound = None
        self.hide()
        self.toggled.connect(self._changed)

    def load(self, record, library, scope):
        self.record, self.library, self.scope = record, library, scope
        self.bound = None
        supported = bool(library and view_definition(record))
        self.setVisible(supported)
        value = preset_default(library, record) if supported else False
        row = getattr(self.owner, "_media_queue_editor_row", -1)
        queue = getattr(self.owner, "queue", [])
        if supported and 0 <= row < len(queue):
            item = queue[row]
            if (
                item.get("media_id") == record["id"]
                and ("guest" if item.get("_guest_media") else "host") == scope
            ):
                self.bound = item
                if type(item.get("html_remember_last_view")) is bool:
                    value = item["html_remember_last_view"]
        self.blockSignals(True)
        self.setChecked(value)
        self.blockSignals(False)

    def snapshot(self, item):
        if (
            self.record
            and item.get("media_id", self.record["id"]) == self.record["id"]
            and view_definition(self.record)
        ):
            item["html_remember_last_view"] = self.isChecked()

    def reset_default(self):
        if self.record and self.library:
            self.blockSignals(True)
            self.setChecked(preset_default(self.library, self.record))
            self.blockSignals(False)

    def _changed(self, value):
        if (
            self.bound is not None
            and any(item is self.bound for item in self.owner.queue)
            and self.record
            and self.bound.get("media_id") == self.record["id"]
        ):
            self.bound["html_remember_last_view"] = bool(value)
            self.owner._save_session()
