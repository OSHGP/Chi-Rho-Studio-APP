from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

source = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


assert "def normalize_church_identity(" in source
assert 'field: str(source.get(field, "") or "").strip()' in source

assert '"settings.navigation.church_identity"' in source
assert '"Church Identity"' in source
assert "def _church_identity_page(" in source
assert "self.church_identity_name_entry" in source
assert "self.church_identity_logo_label" in source
assert "self.church_identity_address_entry = QPlainTextEdit()" in source
assert "self.church_identity_phone_entry" in source
assert "self.church_identity_bible_verse_entry = QPlainTextEdit()" in source
assert "self.church_identity_saying_entry" in source

settings_values = source.split(
    "def values(self) -> dict:",
    1,
)[1].split(
    "\n\nclass MainWindow",
    1,
)[0]

assert '"church_identity": normalize_church_identity(' in settings_values
assert '"logo_url": self._church_identity_logo_value' in settings_values

assert "self.church_identity = normalize_church_identity(None)" in source
assert '"church_identity": copy.deepcopy(self.church_identity)' in source

settings_load = source.split(
    "def _set_settings(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "self.church_identity = normalize_church_identity(" in settings_load
assert 'settings.get("church_identity")' in settings_load

commit_settings = source.split(
    "def _commit_settings_dialog_draft",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

# Settings autosave owns Church Identity persistence. The draft is normalized,
# its logo is installed into workspace-owned user assets, and the still-open
# dialog is updated with the portable saved URL.
assert "church_identity = normalize_church_identity(" in commit_settings
assert "self._install_church_logo(" in commit_settings
assert 'values["church_identity"] = church_identity' in commit_settings

installer = source.split(
    "def _install_church_logo",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert '"church_logo.*"' in installer
assert 'f"church_logo{suffix}"' in installer
assert 'return f"/user-assets/{target.name}"' in installer

# Church Identity is workspace-owned. It must not become part of the
# Service Plan presentation snapshot merely because the Settings model
# knows about it.
presentation_snapshot = source.split(
    "def _service_plan_presentation_snapshot",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "church_identity" not in presentation_snapshot


# Church Identity and Idle/Logo visual confirmation.
assert "self.church_identity_logo_thumbnail = QLabel()" in source
assert "self.idle_logo_thumbnail = QLabel()" in source

# Idle/Logo can deliberately consume Church Identity without overwriting
# the separately preserved custom Idle image.
assert '"idle_use_church_logo"' in source
assert "self.idle_use_church_logo_check = QCheckBox(" in source
assert '"settings.idle.use_church_logo"' in source
assert '"settings.idle.view_church_info"' in source
assert (
    "self.idle_logo_custom_buttons.setVisible("
    in source
)
assert "def _effective_idle_logo_url(" in source
assert 'self.church_identity.get("logo_url", "")' in source
assert (
    '"idle_use_church_logo": '
    "self.idle_use_church_logo_check.isChecked()"
    in source
)
assert 'settings.get("idle_use_church_logo", False)' in source

# All known live/temporary Idle presentation paths resolve the effective
# source instead of blindly using the saved custom idle_logo_url.
assert source.count("self._effective_idle_logo_url()") >= 5

# The workspace choice does not become foreign Service Plan authority.
presentation_snapshot = source.split(
    "def _service_plan_presentation_snapshot",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "church_identity" not in presentation_snapshot
assert "idle_use_church_logo" not in presentation_snapshot


# ---------------------------------------------------------------------------
# Church Identity Settings redesign
# ---------------------------------------------------------------------------

# Keep the workspace/public Church Identity surface deliberately small.
fields_block = source.split(
    "CHURCH_IDENTITY_FIELDS = (",
    1,
)[1].split(
    ")",
    1,
)[0]

actual_fields = [
    line.strip().rstrip(",").strip('"')
    for line in fields_block.splitlines()
    if line.strip()
]

assert actual_fields == [
    "name",
    "logo_url",
    "address",
    "phone",
    "bible_verse",
    "saying",
]


church_page = source.split(
    "    def _church_identity_page(",
    1,
)[1].split(
    "    def _application_page(",
    1,
)[0]


# The page is organized as native CRS Settings groups instead of one long
# undifferentiated form.
assert "identity_group = _InfoGroupBox(" in church_page
assert "contact_group = _InfoGroupBox(" in church_page
assert "shared_content_group = _InfoGroupBox(" in church_page

assert '"settings.church_identity.identity_group"' in church_page
assert '"settings.church_identity.contact_group"' in church_page
assert '"settings.church_identity.shared_content_group"' in church_page

# Each group uses CRS click-to-show information help.
assert church_page.count(".setInfoToolTip(") >= 3


# Existing settled Church Identity controls remain authoritative.
for control in (
    "self.church_identity_name_entry",
    "self.church_identity_logo_thumbnail",
    "self.church_identity_logo_label",
    "self.church_identity_address_entry",
    "self.church_identity_phone_entry",
    "self.church_identity_bible_verse_entry",
    "self.church_identity_saying_entry",
):
    assert control in church_page, control


# Church Identity participates in the per-section Restore Defaults framework.
assert (
    "restore_defaults=self._restore_church_identity_defaults"
    in source
)
assert "def _restore_church_identity_defaults(" in source

restore_defaults = source.split(
    "    def _restore_church_identity_defaults(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

# Factory Church Identity is optional/empty.
for expected in (
    "self.church_identity_name_entry.clear()",
    'self._church_identity_logo_value = ""',
    "self.church_identity_address_entry.clear()",
    "self.church_identity_phone_entry.clear()",
    "self.church_identity_bible_verse_entry.clear()",
    "self.church_identity_saying_entry.clear()",
    "self._refresh_church_identity_logo_preview()",
    "self._refresh_idle_logo_controls()",
    "self._appearance_preview_changed()",
):
    assert expected in restore_defaults, expected


# Restore edits only the Settings draft. Normal section-navigation/Close
# autosave remains the persistence path.
for forbidden in (
    "_commit_settings_draft(",
    "_commit_settings_dialog_draft(",
    "_set_settings(",
    "_save_session(",
    "_apply_output_settings(",
):
    assert forbidden not in restore_defaults, forbidden


# Clearing Church Identity must not silently change the separate Idle/Logo
# preference that says whether Idle should consume the Church Logo.
assert "idle_use_church_logo_check.setChecked" not in restore_defaults
assert "_idle_use_church_logo =" not in restore_defaults


# CRS-aware HTML Preview/Bake continues to resolve Church values from the
# current Settings draft rather than requiring Settings to close first.
draft_identity = source.split(
    "    def _draft_church_identity_for_html_scene_preview(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

for draft_control in (
    "self.church_identity_name_entry.text()",
    "self._church_identity_preview_logo_url()",
    "self.church_identity_address_entry.toPlainText()",
    "self.church_identity_phone_entry.text()",
    "self.church_identity_bible_verse_entry.toPlainText()",
    "self.church_identity_saying_entry.text()",
):
    assert draft_control in draft_identity, draft_control



# ---------------------------------------------------------------------------
# Church Identity saved links foundation
# ---------------------------------------------------------------------------

# Link types are CRS-defined categories. Churches supply their own display
# names and may save more than one link of the same type.
assert "CHURCH_LINK_TYPES = (" in source
for link_type in (
    "website",
    "donation",
    "social",
    "livestream",
    "contact",
    "registration",
    "other",
):
    assert f'"{link_type}"' in source, link_type

# Church Identity keeps its existing scalar fields and adds a separate
# repeatable saved-links collection.
assert "def normalize_church_links(" in source

normalize_identity = source.split(
    "def normalize_church_identity(",
    1,
)[1].split(
    "\n\ndef ",
    1,
)[0]

assert '"links"' in normalize_identity
assert "normalize_church_links(" in normalize_identity


# The Church Identity Settings page owns a draft list of saved links.
church_page = source.split(
    "    def _church_identity_page(",
    1,
)[1].split(
    "    def _application_page(",
    1,
)[0]

assert "self._church_identity_links" in church_page
assert "self._church_identity_links_group()" in church_page

links_group = source.split(
    "    def _church_identity_links_group(",
    1,
)[1].split(
    "    def _begin_add_church_link(",
    1,
)[0]

assert '"settings.church_identity.links_group"' in links_group
assert '"settings.church_identity.add_link"' in links_group


# Add Link is inline and exposes only operator-facing Name, Type, and URL.
for method in (
    "_church_identity_links_group",
    "_begin_add_church_link",
    "_save_church_link_editor",
    "_cancel_church_link_editor",
    "_remove_church_link",
    "_refresh_church_identity_links",
):
    assert f"def {method}(" in source, method

for control in (
    "self.church_link_name_entry",
    "self.church_link_type_combo",
    "self.church_link_url_entry",
):
    assert control in source, control

assert '"settings.church_identity.link_name"' in source
assert '"settings.church_identity.link_type"' in source
assert '"settings.church_identity.link_url"' in source
assert '"settings.church_identity.save_link"' in source


# Saving a newly created link gives it a stable internal identity. The UUID is
# implementation detail and is not an operator-facing form field.
save_link = source.split(
    "    def _save_church_link_editor(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "uuid.uuid4().hex" in save_link
assert '"id"' in save_link
assert '"name"' in save_link
assert '"type"' in save_link
assert '"url"' in save_link

# Name and URL must be present before a draft can become a saved link.
assert "if not name" in save_link
assert "if not url" in save_link


# Saved cards show the church-defined name and URL, while QR actions are part
# of the saved-link presentation rather than the Add Link editor.
refresh_links = source.split(
    "    def _refresh_church_identity_links(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert '"settings.church_identity.preview_qr"' in refresh_links
assert '"settings.church_identity.copy_export_qr"' in refresh_links
assert '"settings.church_identity.remove_link"' in refresh_links


# Settings values persist the saved-link draft through Church Identity.
settings_values = source.split(
    "def values(self) -> dict:",
    1,
)[1].split(
    "\n\nclass MainWindow",
    1,
)[0]

assert '"links": copy.deepcopy(' in settings_values
assert "self._church_identity_links" in settings_values


# Restore Defaults clears saved links together with the scalar Church Identity
# fields, but still relies on ordinary Settings autosave for persistence.
restore_defaults = source.split(
    "    def _restore_church_identity_defaults(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "self._church_identity_links.clear()" in restore_defaults
assert "self._refresh_church_identity_links()" in restore_defaults

for forbidden in (
    "_commit_settings_draft(",
    "_commit_settings_dialog_draft(",
    "_set_settings(",
    "_save_session(",
):
    assert forbidden not in restore_defaults


# Church Identity remains workspace-owned and outside Service Plan authority.
presentation_snapshot = source.split(
    "def _service_plan_presentation_snapshot",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "church_identity" not in presentation_snapshot


# ---------------------------------------------------------------------------
# Church Identity saved-link capacity + in-place Edit contract
# ---------------------------------------------------------------------------

# Church Identity is deliberately not a general bookmark manager.
assert "MAX_CHURCH_IDENTITY_LINKS = 25" in source

normalize_links = source.split(
    "def normalize_church_links(",
    1,
)[1].split(
    "\n\ndef ",
    1,
)[0]

assert "MAX_CHURCH_IDENTITY_LINKS" in normalize_links


# Saved Links header shows current usage and the fixed maximum beside Add.
links_group = source.split(
    "    def _church_identity_links_group(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "self.church_link_count_label = QLabel()" in links_group
assert "self.church_link_count_label" in links_group
assert "self.church_link_add_button" in links_group


# The list refresh owns the visible count and Add-button capacity state.
refresh_links = source.split(
    "    def _refresh_church_identity_links(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "MAX_CHURCH_IDENTITY_LINKS" in refresh_links
assert "self.church_link_count_label.setText(" in refresh_links
assert "self.church_link_add_button.setEnabled(" in refresh_links
assert '"settings.church_identity.max_links_tooltip"' in refresh_links


# Add remains at the top and refuses to open once capacity is reached.
begin_add = source.split(
    "    def _begin_add_church_link(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "MAX_CHURCH_IDENTITY_LINKS" in begin_add
assert "len(self._church_identity_links)" in begin_add


# Add Save also enforces capacity so UI state cannot bypass the limit.
save_add = source.split(
    "    def _save_church_link_editor(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "MAX_CHURCH_IDENTITY_LINKS" in save_add
assert "uuid.uuid4().hex" in save_add


# Editing a saved link no longer moves the operator to the top Add editor.
# It marks that stable ID as the active edit and re-renders the list.
edit_link = source.split(
    "    def _edit_church_link(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "self._editing_church_link_id = link_id" in edit_link
assert "self._refresh_church_identity_links()" in edit_link
assert "self.church_link_name_entry.setText(" not in edit_link
assert "self.church_link_url_entry.setText(" not in edit_link


# One saved card becomes the editor in place.
assert "def _church_link_edit_card(" in source
assert "def _save_church_link_edit(" in source
assert "def _cancel_church_link_edit(" in source

edit_card = source.split(
    "    def _church_link_edit_card(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

for expected in (
    "self.church_link_edit_name_entry",
    "self.church_link_edit_type_combo",
    "self.church_link_edit_url_entry",
    '"settings.church_identity.cancel_link"',
    '"settings.church_identity.save_link"',
):
    assert expected in edit_card, expected


# The normal card renderer substitutes the edit card only for the selected ID.
assert "_editing_church_link_id" in refresh_links
assert "_church_link_edit_card(" in refresh_links


# Saving an edit updates Name / Type / URL only. The existing stable ID is
# deliberately preserved.
save_edit = source.split(
    "    def _save_church_link_edit(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert 'existing["name"] = name' in save_edit
assert 'existing["type"] = link_type' in save_edit
assert 'existing["url"] = url' in save_edit
assert 'existing["id"] =' not in save_edit
assert "uuid.uuid4()" not in save_edit
assert "self._editing_church_link_id = None" in save_edit
assert "self._refresh_church_identity_links()" in save_edit


# Cancel restores the unchanged card in the same list position.
cancel_edit = source.split(
    "    def _cancel_church_link_edit(",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "self._editing_church_link_id = None" in cancel_edit
assert "self._refresh_church_identity_links()" in cancel_edit


# Compact saved cards retain Name left / Type right.
assert "def _church_link_type_label(" in source
assert "name_type_row = QHBoxLayout()" in refresh_links
assert "name_type_row.addWidget(name_label)" in refresh_links
assert "name_type_row.addStretch(1)" in refresh_links
assert "name_type_row.addWidget(type_label)" in refresh_links
assert '"settings.church_identity.edit_link"' in refresh_links

print("Church Identity contract tests passed.")
