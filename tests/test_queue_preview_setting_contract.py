from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    source = (ROOT / "chi_rho_studio/main_window.py").read_text(
        encoding="utf-8"
    )

    settings_dialog = source.split(
        "class SettingsDialog(QDialog):", 1
    )[1].split(
        "class MainWindow(QMainWindow):", 1
    )[0]

    assert (
        'tr("settings.navigation.service_queue", "Service Queue")'
        in settings_dialog
    )
    assert "self._service_queue_page(values)" in settings_dialog
    assert "self.queue_previews_check = QCheckBox(" in settings_dialog
    assert (
        'bool(values.get("queue_previews_enabled", True))'
        in settings_dialog
    )
    assert (
        '"queue_previews_enabled": '
        "self.queue_previews_check.isChecked(),"
        in settings_dialog
    )

    snapshot = source.split(
        "    def _settings_snapshot(self) -> dict:", 1
    )[1].split(
        "    def _set_settings(self, settings: dict) -> None:", 1
    )[0]
    assert (
        '"queue_previews_enabled": self.queue_previews_enabled,'
        in snapshot
    )

    loaded_settings = source.split(
        "    def _set_settings(self, settings: dict) -> None:", 1
    )[1]
    assert (
        'settings.get("queue_previews_enabled", True)'
        in loaded_settings
    )

    schedule = source.split(
        "    def _schedule_queue_thumbnail(self, item: dict) -> None:", 1
    )[1].split(
        "    def _enqueue_queue_thumbnail(self, item: dict) -> None:", 1
    )[0]
    enqueue = source.split(
        "    def _enqueue_queue_thumbnail(self, item: dict) -> None:", 1
    )[1].split(
        "    def _cancel_queue_thumbnail_job(", 1
    )[0]

    gate = 'getattr(self, "queue_previews_enabled", True)'
    assert gate in schedule
    assert gate in enqueue

    # Generation being disabled must not hide already-created previews.
    hover = source.split(
        "    def _queue_hover_preview(self, row: int):", 1
    )[1].split(
        "    def _queue_label(self, item: dict) -> str:", 1
    )[0]
    assert "queue_previews_enabled" not in hover
    assert "occurrence_thumbnail_path(" in hover
    assert "QPixmap(str(thumbnail_path))" in hover

    print("Queue preview setting contract tests passed.")


if __name__ == "__main__":
    main()
