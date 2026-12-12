"""Read-only main-library Bake warnings; hashing stays on the existing worker."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QObject, QPointF, QTimer, Qt, QRectF
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QFont
from PySide6.QtWidgets import QApplication, QStyledItemDelegate, QStyle, QStyleOptionViewItem

from .settings_bake_status import BakeStatusRequest, SettingsBakeStatusWorker


QUEUE_INDICATOR_SIZE = 14


def _indicator_icon(paint) -> QIcon:
    """Use the Bake indicator's native decoration size at both pixel ratios."""
    icon = QIcon()
    for scale in (1, 2):
        size = QUEUE_INDICATOR_SIZE
        pixmap = QPixmap(size * scale, size * scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        pixmap.setDevicePixelRatio(scale)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint(painter, QRectF(0, 0, size, size))
        painter.end()
        icon.addPixmap(pixmap)
    return icon


def rebake_oven_icon(*, color: str | None = None) -> QIcon:
    """Render the same toaster oven in amber or a queue-specific color."""
    from pathlib import Path
    from PySide6.QtSvg import QSvgRenderer

    asset = Path(__file__).resolve().parent.parent / "assets" / "oven_rebake_warning.svg"
    renderer = (
        QSvgRenderer(str(asset)) if color is None else
        QSvgRenderer(QByteArray(asset.read_bytes().replace(
            b"#d9a32a", color.encode("ascii")
        )))
    )
    return _indicator_icon(renderer.render) if renderer.isValid() else QIcon()


def queue_repair_icon() -> QIcon:
    """Paint the amber wrench in the same slot as the blue Bake indicator."""
    path = QPainterPath(QPointF(13, 4))
    path.cubicTo(QPointF(10, 5), QPointF(9, 8), QPointF(10, 11))
    path.lineTo(QPointF(4, 17))
    path.quadTo(QPointF(3, 19), QPointF(5, 21))
    path.quadTo(QPointF(7, 22), QPointF(9, 20))
    path.lineTo(QPointF(15, 14))
    path.cubicTo(QPointF(19, 15), QPointF(22, 12), QPointF(21, 8))
    path.lineTo(QPointF(17, 10))
    path.lineTo(QPointF(14, 7))
    path.lineTo(QPointF(16, 3))
    path.quadTo(QPointF(14, 3), QPointF(13, 4))

    def paint(painter, bounds):
        # Keep the accepted glyph scale and center it in the shared canvas.
        painter.translate(bounds.center())
        painter.scale(0.65, 0.65)
        painter.translate(-12, -12)
        pen = QPen(QColor("#e3b64b"))
        pen.setWidthF(1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

    return _indicator_icon(paint)


def capture_library_requests(owner, widget):
    """Snapshot editable Host sources using the same Theme selection as Details."""
    from .html_scene_manifest import find_html_scene_theme_control
    from .html_scene_values import resolve_html_scene_control_values

    profiles = owner.theme_profiles
    media_theme = profiles.get(owner.theme_assignments.get("announcement", "sanctuary"),
                               profiles["sanctuary"])
    requests = []
    for row in range(widget.count()):
        data = widget.item(row).data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, dict) or data.get("media_source") != "host":
            continue
        visible_id = str(data.get("media_id", ""))
        logical = owner.media_library.editable_source_for(visible_id)
        if (not isinstance(logical, dict) or logical.get("kind") != "html"
                or not isinstance(logical.get("crs_scene_manifest"), dict)):
            continue
        manifest = logical["crs_scene_manifest"]
        effective_theme = media_theme
        control = find_html_scene_theme_control(manifest)
        if control is not None:
            try:
                values = resolve_html_scene_control_values(manifest, logical.get("crs_scene_values"))
            except ValueError:
                # The worker classifies invalid saved controls as stale.
                values = {}
            selected = values.get(str(control.get("id", "")))
            if isinstance(selected, str) and selected.startswith("crs:") and selected != "crs:media":
                effective_theme = profiles.get(selected.removeprefix("crs:"), media_theme)
        request = BakeStatusRequest.capture(
            visible_id, owner.media_library, logical,
            user_assets_dir=owner.user_assets_dir,
            church_identity=owner.church_identity,
            effective_theme=effective_theme, media_theme=media_theme,
            theme_profiles=profiles,
        )
        requests.append(request)
        if request.variants:
            from dataclasses import replace
            requests.extend(replace(variant, visible_id=visible_id+'::'+variant.visible_id)
                            for variant in request.variants)
    return requests


BAKE_WARNING_ROLE = Qt.ItemDataRole.UserRole + 1
BAKE_UNBAKED_ROLE = Qt.ItemDataRole.UserRole + 2

MEDIA_PICKER_MISSING_TOOLTIP_ROLE = Qt.ItemDataRole.UserRole + 3


def set_media_picker_missing_tooltip(item, message):
    """Update file availability while preserving any Bake warning on this row."""
    previous = item.data(MEDIA_PICKER_MISSING_TOOLTIP_ROLE) or ""
    tooltip = item.toolTip()
    if previous:
        tooltip = "" if tooltip == previous else tooltip.removeprefix(previous + "\n")
    item.setData(MEDIA_PICKER_MISSING_TOOLTIP_ROLE, message)
    item.setToolTip("\n".join(part for part in (message, tooltip) if part))


class _MediaBakeIconDelegate(QStyledItemDelegate):
    """Paint warning independently of Qt's icon decoration geometry."""

    def __init__(self, parent, icon):
        super().__init__(parent)
        self.warning_icon = icon
        self.unbaked_icon = rebake_oven_icon(color="#d9534f")

    def paint(self, painter, option, index):
        visual = QStyleOptionViewItem(option)
        self.initStyleOption(visual, index)
        stale = bool(index.data(BAKE_WARNING_ROLE))
        if stale:
            # Keep the entire row selection background, but never draw text
            # underneath the right-aligned warning icon.
            room = 20
            available = max(0, visual.rect.width() - room - 6)
            visual.text = visual.fontMetrics.elidedText(
                visual.text, Qt.TextElideMode.ElideRight, available
            )
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, visual, painter, option.widget)
        if stale and not self.warning_icon.isNull():
            size = 14
            target = visual.rect.adjusted(0, 0, -3, 0)
            x = (target.left() + 3 if visual.direction == Qt.LayoutDirection.RightToLeft
                 else target.right() - size + 1)
            y = target.top() + (target.height() - size) // 2
            (self.unbaked_icon if index.data(BAKE_UNBAKED_ROLE) else self.warning_icon).paint(
                painter, x, y, size, size
            )


class MediaBakeIndicators(QObject):
    def __init__(self, owner, worker=None):
        super().__init__(owner)
        self.owner = owner
        self.icon = rebake_oven_icon()
        self.delegate = _MediaBakeIconDelegate(owner.media_list, self.icon)
        owner.media_list.setItemDelegate(self.delegate)
        self.worker = worker if worker is not None else SettingsBakeStatusWorker()
        self.generation = None
        self.tooltips = {}
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.apply_results)
        owner.destroyed.connect(lambda *_args, worker=self.worker: worker.close())

    def refresh(self, requests):
        self.timer.stop()
        self.worker.invalidate()
        self.tooltips = {}
        widget = self.owner.media_list
        for row in range(widget.count()):
            item = widget.item(row)
            data = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(data, dict) and data.get("media_source") == "host":
                self.tooltips[str(data.get("media_id", ""))] = item.toolTip()
        self.generation = self.worker.submit(requests) if requests else None
        if self.generation is not None:
            self.timer.start()

    def apply_results(self):
        result = self.worker.take_result()
        if result is None:
            return
        generation, statuses = result
        if generation != self.generation:
            return
        self.timer.stop()
        by_id = dict(statuses)
        self.owner._named_bake_statuses = by_id
        named_panel = getattr(self.owner, 'named_bake_front', None)
        if named_panel is not None:
            named_panel.apply_statuses(by_id)
        widget = self.owner.media_list
        for row in range(widget.count()):
            item = widget.item(row)
            data = item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(data, dict) or data.get("media_source") != "host":
                continue
            media_id = str(data.get("media_id", ""))
            if media_id not in by_id:
                continue
            stale = by_id[media_id] in {"stale", "unbaked", "error"}
            # Avoid DecorationRole: even a visually hidden icon shifts Qt text.
            unbaked = by_id[media_id] == "unbaked"
            item.setData(BAKE_WARNING_ROLE, stale or unbaked)
            item.setData(BAKE_UNBAKED_ROLE, unbaked)
            tooltip = item.data(MEDIA_PICKER_MISSING_TOOLTIP_ROLE)
            if tooltip is None:
                tooltip = self.tooltips.get(media_id, "")
            if unbaked:
                tooltip = "\n".join(part for part in (
                    tooltip, self.owner.i18n.tr(
                        "media.no_baked_scene", "No baked scenes available. Bake a preset before using it."
                    )
                ) if part)
            elif stale:
                title = self.owner.i18n.tr("media.bake_needs_rebake", "Needs Re-Bake")
                note = self.owner.i18n.tr(
                    "media.library_rebake_tooltip",
                    "Source settings or package changed. Playback uses the previous Bake until you Re-Bake.",
                )
                tooltip = "\n".join(part for part in (tooltip, title, note) if part)
            item.setToolTip(tooltip)


def refresh_media_bake_indicators(owner):
    controller = getattr(owner, "_media_bake_indicators", None)
    if controller is None:
        controller = owner._media_bake_indicators = MediaBakeIndicators(owner)
    controller.refresh(capture_library_requests(owner, owner.media_list))
