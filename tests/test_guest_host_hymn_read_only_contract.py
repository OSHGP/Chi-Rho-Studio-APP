from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "chi_rho_studio" / "main_window.py"
EN = ROOT / "locales" / "en-US.json"
RU = ROOT / "locales" / "ru-RU.json"


def method_block(source: str, name: str, next_name: str) -> str:
    start = source.index(f"    def {name}(")
    end = source.index(f"    def {next_name}(", start)
    return source[start:end]


def run() -> None:
    source = MAIN.read_text(encoding="utf-8")
    en = EN.read_text(encoding="utf-8")
    ru = RU.read_text(encoding="utf-8")

    # Settings retains both owners and must never identify a row by integer ID
    # alone once a Guest hymn library is mounted.
    assert "self.host_hymn_database = hymn_database" in source
    assert "def _selected_settings_hymn_key(" in source
    assert "def _settings_hymn_database_for_source(" in source
    assert '("host", self.host_hymn_database)' in source
    assert "source_databases.append(" in source
    assert '("guest", self.guest_hymn_database)' in source
    assert 'hymn["_hymn_source"] = source' in source
    assert "select_item.setData(Qt.UserRole, hymn_key)" in source
    assert "row = table.currentRow()" in source
    assert "for column in (1, 0):" in source
    assert "lambda _checked=False: self._settings_edit_hymn()" in source

    refresh = method_block(
        source,
        "_refresh_settings_hymn_results",
        "_settings_hymn_visible_keys",
    )
    assert "read_only = self._settings_hymn_is_read_only(hymn_key)" in refresh
    assert "if not read_only:" in refresh
    assert "select_flags |= Qt.ItemFlag.ItemIsUserCheckable" in refresh
    assert '"hymns.guest_hymn_label"' in refresh
    assert '_operator_icon("info" if read_only else "edit")' in refresh

    actions = method_block(
        source,
        "_refresh_settings_hymn_action_states",
        "_refresh_settings_hymn_results",
    )
    assert 'self.translator.tr("common.view", "View")' in actions
    assert 'self.translator.tr("common.edit", "Edit")' in actions

    # Host records open the existing editor shell in true read-only Details
    # mode: selectable/copyable text, disabled rights combo, and Close only.
    assert "read_only: bool = False" in source
    assert "self.read_only = bool(read_only)" in source
    assert 'tr("hymns.details_title", "Hymn Details")' in source
    assert "entry.setReadOnly(True)" in source
    assert "self.rights_combo.setEnabled(False)" in source
    assert "self.lyrics_editor.setReadOnly(True)" in source
    assert "QDialogButtonBox.StandardButton.Close" in source

    edit = method_block(
        source,
        "_settings_edit_hymn",
        "_settings_delete_hymn",
    )
    assert "read_only = self._settings_hymn_is_read_only(hymn_key)" in edit
    assert "if not read_only and not save_current(current_key, data):" in edit
    assert "read_only=read_only" in edit
    assert "if self._settings_hymn_is_read_only(current_key):" in edit
    assert "if str(key[0]) == source" in edit

    delete = method_block(
        source,
        "_settings_delete_hymn",
        "_settings_import_hymn_paths",
    )
    assert "if not self._settings_hymn_is_read_only(key)" in delete
    assert "database.delete(int(key[1]))" in delete

    # The Guest note documents the ownership rule in both shipped locales.
    assert "Host hymns are available here as read-only references" in en
    assert "Гимны основной библиотеки доступны здесь только для просмотра" in ru
    assert '"view": "Просмотр"' in ru

    print("Guest Host hymn read-only Settings contract tests passed.")


if __name__ == "__main__":
    run()
