from __future__ import annotations

import json
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]

SOURCE = (
    PROJECT_ROOT
    / "chi_rho_studio"
    / "main_window.py"
).read_text(encoding="utf-8")


def method_body(name: str) -> str:
    marker = f"    def {name}("
    start = SOURCE.find(marker)
    assert start >= 0, f"Missing method: {name}"

    end = SOURCE.find(
        "\n    def ",
        start + len(marker),
    )
    if end < 0:
        end = len(SOURCE)

    return SOURCE[start:end]


media_details = SOURCE.split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[1].split(
    "class ScenePackageDetailsDialog",
    1,
)[0]

scene_loader = method_body(
    "_load_scene_controls"
)
scene_values = method_body(
    "_scene_control_values"
)


# ------------------------------------------------------------
# Native repeatable widget architecture
# ------------------------------------------------------------

assert (
    "class _HtmlSceneRepeatableDragHandle(QLabel):"
    in SOURCE
)
assert (
    "class _HtmlSceneRepeatableDropList(QWidget):"
    in SOURCE
)
assert (
    "class _HtmlSceneRepeatableEditor(QWidget):"
    in SOURCE
)

# Repeatable reordering deliberately does not use Qt's native QDrag/drop
# machinery. CRS owns one continuous held-mouse gesture from initial grab
# through scrolling, reversal, and final release.
assert (
    "class _HtmlSceneRepeatableDropOverlay(QWidget):"
    not in SOURCE
)

repeatable_handle = SOURCE.split(
    "class _HtmlSceneRepeatableDragHandle(QLabel):",
    1,
)[1].split(
    "class _HtmlSceneRepeatableDropList(QWidget):",
    1,
)[0]

assert 'self.setText("⠿")' in repeatable_handle
assert "dragStarted = Signal(int)" in repeatable_handle
assert "dragMoved = Signal(QPoint)" in repeatable_handle
assert "dragFinished = Signal(QPoint)" in repeatable_handle
assert "QApplication.startDragDistance()" in repeatable_handle
assert "self.grabMouse()" in repeatable_handle
assert "self.releaseMouse()" in repeatable_handle
assert "event.globalPosition().toPoint()" in repeatable_handle
assert "self.dragStarted.emit(" in repeatable_handle
assert "self.dragMoved.emit(" in repeatable_handle
assert "self.dragFinished.emit(" in repeatable_handle

# Native QDrag must not be reintroduced for repeatable row sorting. Other
# unrelated CRS widgets may still legitimately use QDrag/QMimeData.
assert "QDrag(" not in repeatable_handle
assert "QMimeData(" not in repeatable_handle
assert "MIME_TYPE" not in repeatable_handle


# The row list owns insertion position, heatmap scrolling, and the reorder
# emitted when the held mouse button is finally released.
repeatable_drop = SOURCE.split(
    "class _HtmlSceneRepeatableDropList(QWidget):",
    1,
)[1].split(
    "class _HtmlSceneRepeatableEditor(QWidget):",
    1,
)[0]

assert "reorderRequested = Signal(int, int)" in repeatable_drop
assert "self._drop_line" in repeatable_drop
assert "def _insertion_for_y(" in repeatable_drop
assert "def _drop_row_for_global_position(" in repeatable_drop
assert "def beginDrag(" in repeatable_drop
assert "def handleDragPosition(" in repeatable_drop
assert "def endDrag(" in repeatable_drop
assert "self._drag_active" in repeatable_drop
assert "self._active_source_row" in repeatable_drop

# Releasing the same held gesture resolves the current insertion location and
# emits one reorder request.
assert "source_row =" in repeatable_drop
assert "drop_row =" in repeatable_drop
assert "self.reorderRequested.emit(" in repeatable_drop


# Long rows use an invisible vertical scroll field over Media Details:
#
#     top 30%     scroll upward
#     middle 40%  stopped
#     bottom 30%  scroll downward
#
# Horizontal cursor position does not control scrolling.
assert "AUTO_SCROLL_ZONE_RATIO = 0.30" in repeatable_drop
assert "AUTO_SCROLL_INTERVAL_MS = 30" in repeatable_drop
assert "AUTO_SCROLL_MIN_STEP = 3" in repeatable_drop
assert "AUTO_SCROLL_MAX_STEP = 14" in repeatable_drop
assert "self._auto_scroll_timer = QTimer(self)" in repeatable_drop
assert "def _scroll_area(" in repeatable_drop
assert "isinstance(" in repeatable_drop
assert "QScrollArea" in repeatable_drop
assert "def _update_auto_scroll(" in repeatable_drop
assert "def _auto_scroll_tick(" in repeatable_drop
assert "QCursor.pos()" in repeatable_drop

assert "window = scroll_area.window()" in repeatable_drop
assert "window.mapFromGlobal(" in repeatable_drop
assert "viewport = scroll_area.viewport()" in repeatable_drop
assert "viewport.mapFromGlobal(" in repeatable_drop

assert "top_limit = zone_height" in repeatable_drop
assert "bottom_limit =" in repeatable_drop
assert "direction = -1" in repeatable_drop
assert "direction = 1" in repeatable_drop
assert "Neutral center field." in repeatable_drop

# Depth into the active zone controls a deliberately moderate scrolling speed.
assert "intensity = max(" in repeatable_drop
assert "AUTO_SCROLL_MIN_STEP" in repeatable_drop
assert "AUTO_SCROLL_MAX_STEP" in repeatable_drop

# Absolute scrollbar limits stop scrolling but do not cancel the held gesture,
# allowing the operator to reverse direction without releasing the mouse.
assert "verticalScrollBar()" in repeatable_drop
assert "scrollbar.minimum()" in repeatable_drop
assert "scrollbar.maximum()" in repeatable_drop
assert "self._auto_scroll_step = 0" in repeatable_drop

# A stationary held cursor continues to drive scrolling while content moves
# underneath it, and the insertion marker follows that moving content.
assert "global_position = QCursor.pos()" in repeatable_drop
assert "self._drop_row_for_global_position(" in repeatable_drop
assert "self._show_drop_line(" in repeatable_drop


# ------------------------------------------------------------
# Repeatable editor behavior
# ------------------------------------------------------------

repeatable_editor = SOURCE.split(
    "class _HtmlSceneRepeatableEditor(QWidget):",
    1,
)[1].split(
    "class MediaDetailsDialog(QDialog):",
    1,
)[0]

# Manifest bounds are enforced by the native editor.
assert 'control.get("min_items", 0)' in repeatable_editor
assert 'control.get("max_items", 25)' in repeatable_editor
assert "self.min_items" in repeatable_editor
assert "self.max_items" in repeatable_editor

# Operator can insert/remove/reorder rows.
assert "def _add_item(" in repeatable_editor
assert "def _insert_after(" in repeatable_editor
assert "def _remove_item(" in repeatable_editor
assert "def _move_item(" in repeatable_editor
assert "def _reorder_item(" in repeatable_editor
assert "reorderRequested.connect(" in repeatable_editor
assert "drag_handle.dragStarted.connect(" in repeatable_editor
assert "self.drop_list.beginDrag" in repeatable_editor
assert "drag_handle.dragMoved.connect(" in repeatable_editor
assert "self.drop_list.handleDragPosition" in repeatable_editor
assert "drag_handle.dragFinished.connect(" in repeatable_editor
assert "self.drop_list.endDrag" in repeatable_editor

# Up/down controls provide deterministic one-position movement alongside
# held-mouse reordering, including for very large rows.
assert 'move_up_button.setText("↑")' in repeatable_editor
assert 'move_down_button.setText("↓")' in repeatable_editor
assert '"move_up_button": move_up_button' in repeatable_editor
assert '"move_down_button": move_down_button' in repeatable_editor
assert "index > 0" in repeatable_editor
assert "len(self.rows) - 1" in repeatable_editor

# Normal repeatable insertion is owned by each row. The + button inserts
# immediately after that row rather than appending from a global toolbar.
assert "insert_button = QToolButton(row)" in repeatable_editor
assert 'insert_button.setText("+")' in repeatable_editor
assert "self._insert_after(" in repeatable_editor

# A zero-item repeatable still has a recovery affordance, but the global
# empty-state Add control disappears whenever rows exist.
assert "self.empty_add_button = QPushButton(" in repeatable_editor
assert "self.empty_add_button.setVisible(" in repeatable_editor
assert "not self.rows" in repeatable_editor

# Reordering changes the backing row order, not merely presentation.
assert "self.rows.pop(" in repeatable_editor
assert "self.rows.insert(" in repeatable_editor

# Each row has its own child-editor namespace.
assert "child_editors" in repeatable_editor
assert "row_values" in repeatable_editor

# Current foundation child controls are represented natively.
assert 'control_type == "text"' in repeatable_editor
assert '"multiline"' in repeatable_editor
assert '"markdown"' in repeatable_editor
assert 'control_type == "checkbox"' in repeatable_editor
assert 'control_type == "choice"' in repeatable_editor
assert 'control_type == "slider"' in repeatable_editor

# Any child edit/add/remove/reorder reaches Draft Preview / Bake status.
assert "self.changed_callback()" in repeatable_editor

# The widget returns an ordered array of structured row objects.
assert "def values(self) -> list[dict" in repeatable_editor


# ------------------------------------------------------------
# Media Details integration
# ------------------------------------------------------------

assert 'control_type == "repeatable"' in scene_loader
assert "_HtmlSceneRepeatableEditor(" in scene_loader
assert (
    "changed_callback=self._schedule_scene_preview_update"
    in scene_loader
)

assert 'control_type == "repeatable"' in scene_values
assert "editor.values()" in scene_values


# ------------------------------------------------------------
# Localized CRS-owned operator actions
# ------------------------------------------------------------

en = json.loads(
    (
        PROJECT_ROOT
        / "locales"
        / "en-US.json"
    ).read_text(encoding="utf-8")
)
ru = json.loads(
    (
        PROJECT_ROOT
        / "locales"
        / "ru-RU.json"
    ).read_text(encoding="utf-8")
)

for locale in (en, ru):
    media = locale["media"]
    assert media["repeatable_add"]
    assert media["repeatable_remove"]
    assert media["repeatable_drag"]
    assert media["repeatable_move_up"]
    assert media["repeatable_move_down"]


print(
    "CRS HTML scene repeatable-control UI contract tests passed."
)
