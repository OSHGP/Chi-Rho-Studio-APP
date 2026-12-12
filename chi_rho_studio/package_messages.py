"""Localize package diagnostics at UI boundaries, preserving backend records.

Only complete, known message templates are matched. Captured IDs, paths and
author content remain literal; this must never be applied to a whole report
containing filenames or titles. Keep technical diagnostics for unknown errors.
"""
from __future__ import annotations

from functools import lru_cache
import re
from string import Formatter


def _tr(translator, key, default, **values):
    return translator.tr('package_messages.' + key, default, **values)


@lru_cache(maxsize=1)
def _matchers():
    matchers = []
    for key, template in MESSAGE_TEMPLATES.items():
        if '{' not in template:
            continue
        parts = []
        fields = set()
        for literal, field, _format, _conversion in Formatter().parse(template):
            parts.append(re.escape(literal))
            if field:
                parts.append('(?P=' + field + ')' if field in fields
                             else '(?P<' + field + '>.*?)')
                fields.add(field)
        matchers.append((re.compile(''.join(parts), re.DOTALL), key, template))
    return matchers


def _known_message(translator, text):
    key = _EXACT_MESSAGES.get(text)
    if key:
        return _tr(translator, key, text)
    for pattern, key, template in _matchers():
        match = pattern.fullmatch(text)
        if match:
            return _tr(translator, key, template, **match.groupdict())
    return None


def package_error_text(translator, error):
    """Translate one diagnostic, never its surrounding filename/title/report."""
    text = str(error)
    # These wrappers carry another validator's error. Translate that reason
    # separately, without searching/replacing text inside arbitrary values.
    prefix = 'crs-scene.json control'
    if text.startswith(prefix + ': ') or text.startswith(prefix + ' '):
        subject, separator, detail = text[len(prefix):].partition(': ')
        if separator:
            return _tr(translator, 'control_error',
                       'crs-scene.json control{subject}: {detail}',
                       subject=subject,
                       detail=_known_message(translator, detail) or _technical_error(translator, detail))
    prefix = 'crs-scene.json package_id: '
    if text.startswith(prefix):
        detail = text[len(prefix):]
        return _tr(translator, 'package_id_error', 'crs-scene.json package_id: {detail}',
                   detail=_known_message(translator, detail) or _technical_error(translator, detail))
    prefix = 'Could not read crs-scene.json: '
    if text.startswith(prefix):
        return _tr(translator, 'manifest_read_failed',
                   'Could not read crs-scene.json: {detail}',
                   detail=_technical_error(translator, text[len(prefix):]))
    known = _known_message(translator, text)
    if known is not None:
        return known
    return _technical_error(translator, text)


def _technical_error(translator, text):
    """Give a readable reason while retaining unexpected diagnostics verbatim."""
    if re.match(r'.*: line \d+ column \d+ \(char \d+\)\Z', text, re.DOTALL):
        return _tr(translator, 'invalid_json',
                   'The package contains invalid JSON. Technical details: {details}', details=text)
    match = re.match(r'\[Errno (\d+)\]', text)
    if match:
        reasons = {
            '2': ('missing_file', 'A required file or folder was not found. Technical details: {details}'),
            '13': ('permission_denied', 'Access to a package file or folder was denied. Technical details: {details}'),
            '28': ('disk_full', 'There is not enough disk space to process the package. Technical details: {details}'),
        }
        if match[1] in reasons:
            key, default = reasons[match[1]]
            return _tr(translator, key, default, details=text)
    return _tr(translator, 'unexpected',
               '{details}', details=text)


SETTING_LABELS = {
    'Animate': 'animate',
    'Motion mode': 'motion_mode',
    'Direction': 'direction',
    'Angle': 'angle',
    'Speed': 'speed',
    'Travel': 'travel',
    'Gentle Motion': 'gentle_motion',
    'Static display': 'static_display',
    'Animation': 'animation',
    'Theme colors': 'theme_colors',
    'Intensity': 'intensity',
    'Blur': 'blur',
    'Frost': 'frost',
    'Motion modes': 'motion_modes',
    'Directions': 'directions',
    'Angle max': 'angle_max',
    'Slant': 'slant',
    'Motion slant': 'motion_slant',
    'Transparent': 'transparent',
    'Flare intensity': 'flare_intensity',
    'Rotation': 'rotation',
    'Opening size': 'opening_size',
    'Color': 'color',
    'Opacity': 'opacity',
    'Automatic dimming': 'automatic_dimming',
    'Recommended dimming': 'recommended_dimming',
    'Safe region': 'safe_region',
    'Ice coverage': 'ice_coverage',
}

SETTING_VALUES = {
    'On': 'on',
    'Off': 'off',
    'Not supported': 'unsupported',
    'scroll': 'scroll',
    'static': 'static',
    'sway': 'sway',
    'drift': 'drift',
    'up to down': 'up_to_down',
    'down to up': 'down_to_up',
    'left to right': 'left_to_right',
    'right to left': 'right_to_left',
    'orbital': 'orbital',
    'clockwise': 'clockwise',
    'counterclockwise': 'counterclockwise',
    'left': 'left',
    'right': 'right',
}


def _setting_text(translator, value, definitions, namespace):
    definition = definitions.get(value)
    if definition:
        return _tr(translator, namespace + '.' + definition, value)
    return value


def package_warning_text(translator, text):
    """Localize setting-change prose while keeping authored control IDs literal."""
    for ending, key in (
        (': removed or changed control; previous value will not carry over.', 'control_removed'),
        (': value or selected asset is incompatible; the new default will be used.', 'control_incompatible'),
        (': new control limits/defaults change the preserved value.', 'control_limits'),
    ):
        if text.endswith(ending):
            return _tr(translator, key, '{name}' + ending, name=text[:-len(ending)])
    label, separator, detail = text.partition(': ')
    if separator:
        label = _setting_text(translator, label, SETTING_LABELS, 'labels')
        if detail == 'the incoming package no longer supports this capability.':
            return _tr(translator, 'capability_removed',
                       '{name}: the incoming package no longer supports this capability.', name=label)
        before, arrow, after = detail.partition(' -> ')
        if arrow:
            return _tr(translator, 'setting_changed', '{name}: {before} -> {after}',
                       name=label,
                       before=_setting_text(translator, before, SETTING_VALUES, 'values'),
                       after=_setting_text(translator, after, SETTING_VALUES, 'values'))
    return package_error_text(translator, text)


MESSAGE_TEMPLATES = {
    'view_state_invalid': 'view_state must declare version 1 and a schema ID of 1–128 characters.',
    'suggested_name_invalid': 'crs-scene.json suggested_name must be a non-empty string of at most 120 characters without control characters.',
    'capture_definition_required': 'preview_capture needs label, target_label and fields.',
    'capture_labels_invalid': 'preview_capture labels must contain 1-80 printable characters.',
    'capture_fields_invalid': 'preview_capture fields must be 1-16 distinct child IDs.',
    'capture_scalar_fields_required': 'preview_capture fields must name plain scalar child controls.',

    'media_item_was_not_found': 'Media item was not found',
    'the_package_must_contain_exactly_one_manifest_json': 'The package must contain exactly one manifest.json.',
    'expected_one_bounded_manifest_json': 'Expected one bounded manifest.json.',
    'the_installed_copy_is_not_a_regular_package_directory': 'The installed copy is not a regular package directory.',
    'package_directory_symlinks_are_not_supported': 'Package directory symlinks are not supported.',
    'close_the_guest_service_before_updating_host_packages': 'Close the Guest service before updating Host packages.',
    'select_at_least_one_distinct_installed_copy': 'Select at least one distinct installed copy.',
    'allow_the_reviewed_package_javascript_before_updating_selected_copies': 'Allow the reviewed package JavaScript before updating selected copies.',
    'library_settings_changed_after_review_reopen_update_packages': 'Library settings changed after review. Reopen Update Packages.',
    'incoming_package_changed_after_review_reopen_update_packages': 'Incoming package changed after review. Reopen Update Packages.',
    'the_reviewed_package_or_installed_copy_changed_before_replacement': 'The reviewed package or installed copy changed before replacement.',
    'this_copy_is_not_the_valid_reviewed_snapshot': 'This copy is not the valid reviewed snapshot.',
    'review_and_accept_the_listed_setting_changes': 'Review and accept the listed setting changes.',
    'confirm_that_the_selected_legacy_copies_belong_to_this_package': 'Confirm that the selected legacy copies belong to this package.',
    'an_installed_copy_changed_after_review_reopen_update_packages': 'An installed copy changed after review. Reopen Update Packages.',
    'staged_package_does_not_match_the_reviewed_incoming_package': 'Staged package does not match the reviewed incoming package.',
    'invalid_metadata_shape': 'Invalid metadata shape',
    'existing_scene_library_metadata_is_unreadable_it_was_left_unchanged': 'Existing scene library metadata is unreadable; it was left unchanged.',
    'the_manifest_identity_does_not_match_its_installed_folder': 'The manifest identity does not match its installed folder.',
    'select_at_least_one_installed_copy': 'Select at least one installed copy.',
    'an_installed_copy_was_selected_more_than_once': 'An installed copy was selected more than once.',
    'this_zip_has_no_stable_package_id_in_crs_scene_json_import_it_as_another_copy_or_obtain_a_package_revision_that_declares_its_source_id': 'This ZIP has no stable package_id in crs-scene.json. Import it as another copy, or obtain a package revision that declares its source ID.',
    'this_selection_is_not_the_reviewed_installed_copy_snapshot': 'This selection is not the reviewed installed-copy snapshot.',
    'review_and_explicitly_accept_the_listed_setting_resets_before_updating': 'Review and explicitly accept the listed setting resets before updating.',
    'explicitly_confirm_that_selected_unassociated_copies_belong_to_this_source_package': 'Explicitly confirm that selected unassociated copies belong to this source package.',
    'staged_package_does_not_match_the_reviewed_zip': 'Staged package does not match the reviewed ZIP.',
    'this_source_is_not_an_owned_local_package_folder': 'This source is not an owned local package folder.',
    'close_the_guest_service_before_updating_host_images': 'Close the Guest service before updating Host images.',
    'image_library_index_symlinks_are_not_supported': 'Image library index symlinks are not supported.',
    'existing_image_library_is_unreadable_it_was_left_unchanged': 'Existing image library is unreadable; it was left unchanged.',
    'image_library_has_invalid_or_duplicate_identities': 'Image library has invalid or duplicate identities.',
    'library_metadata_symlinks_are_not_supported': 'Library metadata symlinks are not supported.',
    'image_asset_symlinks_are_not_supported': 'Image asset symlinks are not supported.',
    'installed_image_asset_is_missing_or_outside_the_library': 'Installed image asset is missing or outside the library.',
    'image_library_or_settings_changed_after_review_reopen_update_packages': 'Image library or settings changed after review. Reopen Update Packages.',
    'incoming_images_changed_after_review_reopen_update_packages': 'Incoming images changed after review. Reopen Update Packages.',
    'select_at_least_one_distinct_installed_image': 'Select at least one distinct installed image.',
    'installed_image_changed_before_replacement': 'Installed image changed before replacement.',
    'image_destination_symlinks_are_not_supported': 'Image destination symlinks are not supported.',
    'image_destination_escapes_the_library': 'Image destination escapes the library.',
    'image_destination_already_contains_different_bytes': 'Image destination already contains different bytes.',
    'existing_library_settings_are_unreadable_they_were_left_unchanged': 'Existing library settings are unreadable; they were left unchanged.',
    'this_image_is_not_the_valid_reviewed_snapshot': 'This image is not the valid reviewed snapshot.',
    'confirm_that_the_selected_images_belong_to_this_collection': 'Confirm that the selected images belong to this collection.',
    'an_installed_image_changed_after_review_reopen_update_packages': 'An installed image changed after review. Reopen Update Packages.',
    'this_asset_is_shared_by_multiple_library_records': 'This asset is shared by multiple library records.',
    'image_index_rollback_failed_retained_image_assets_for_recovery': 'Image index rollback failed; retained image assets for recovery.',
    'image_collection_contains_an_unsafe_path': 'Image collection contains an unsafe path.',
    'invalid_image_collection_a': 'Invalid image collection {a}.',
    'image_collection_a_is_required': 'Image collection {a} is required.',
    'expected_image_collection_schema_and_format_version_1': 'Expected image collection schema and format_version 1.',
    'invalid_image_collection_id': 'Invalid image collection ID.',
    'image_collection_version_must_use_major_minor_patch': 'Image collection version must use major.minor.patch.',
    'image_collections_must_contain_1_through_500_images': 'Image collections must contain 1 through 500 images.',
    'an_image_may_not_exceed_50_mib': 'An image may not exceed 50 MiB.',
    'invalid_or_unreadable_image': 'Invalid or unreadable image.',
    'image_exceeds_40_million_pixels': 'Image exceeds 40 million pixels.',
    'image_content_does_not_match_its_filename_extension': 'Image content does not match its filename extension.',
    'background_and_card_images_must_be_still_images': 'Background and Card images must be still images.',
    'image_collection_zip_may_not_exceed_200_mib': 'Image collection ZIP may not exceed 200 MiB.',
    'image_collection_items_must_be_objects': 'Image collection items must be objects.',
    'image_collection_ids_must_be_valid_and_unique': 'Image collection IDs must be valid and unique.',
    'image_collection_type_must_be_background_or_card': 'Image collection type must be Background or Card.',
    'image_collections_support_png_jpg_jpeg_and_webp': 'Image collections support PNG, JPG, JPEG, and WebP.',
    'image_keywords_must_be_an_array_of_up_to_100_strings': 'Image keywords must be an array of up to 100 strings.',
    'image_collection_expanded_size_or_file_count_limit_exceeded': 'Image collection expanded-size or file-count limit exceeded.',
    'image_collection_must_contain_exactly_one_manifest_json': 'Image collection must contain exactly one manifest.json.',
    'invalid_image_collection_manifest_location_or_size': 'Invalid image collection manifest location or size.',
    'image_collection_contains_missing_or_undeclared_files': 'Image collection contains missing or undeclared files.',
    'image_collection_contains_duplicate_paths_or_non_regular_files': 'Image collection contains duplicate paths or non-regular files.',
    'card_background_assets_must_exist_inside_their_own_package': 'Card/Background assets must exist inside their own package.',
    'card_background_packages_cannot_load_web_hosted_resources_or_embeds': 'Card/Background packages cannot load web-hosted resources or embeds.',
    'component_package_symlinks_and_outside_assets_are_not_allowed': 'Component package symlinks and outside assets are not allowed.',
    'scene_component_type_must_be_background_or_card': 'Scene component type must be background or card.',
    'invalid_scene_library_item_type': 'Invalid scene library item type.',
    'background_and_card_packages_must_use_confined_html_css_or_a_canvas_worker': 'Background and Card packages must use confined HTML/CSS or a Canvas worker.',
    'visual_defaults_apply_to_backgrounds_and_cards': 'Visual defaults apply to backgrounds and cards.',
    'visual_defaults_must_be_a_dictionary': 'Visual defaults must be a dictionary.',
    'built_in_scene_components_are_read_only': 'Built-in scene components are read-only.',
    'image_type_must_be_background_image_or_card_image': 'Image type must be background_image or card_image.',
    'visual_role_must_be_background_or_card': 'Visual role must be background or card.',
    'choose_a_png_jpg_jpeg_or_webp_image': 'Choose a PNG, JPG, JPEG, or WebP image.',
    'image_files_may_not_exceed_50_mb': 'Image files may not exceed 50 MB.',
    'a_scene_image_with_id_a_is_already_installed': 'A scene image with id {a} is already installed.',
    'install_a_copy_cannot_also_replace_or_override_an_installed_id': 'Install a copy cannot also replace or override an installed id.',
    'close_the_guest_service_before_installing_host_package_copies': 'Close the Guest service before installing Host package copies.',
    'the_selected_scene_component_package_does_not_exist': 'The selected scene component package does not exist.',
    'scene_component_packages_may_not_exceed_50_mb': 'Scene component packages may not exceed 50 MB.',
    'invalid_scene_component_identifier': 'Invalid scene component identifier.',
    'bundled_scene_components_cannot_be_removed': 'Bundled scene components cannot be removed.',
    'no_guest_visual_library_is_mounted': 'No Guest visual library is mounted.',
    'a_package_asset_path_is_invalid': 'A package asset path is invalid.',
    'the_package_asset_is_missing_a': 'The package asset is missing: {a}',
    'scene_component_manifest_must_be_a_json_object': 'Scene component manifest must be a JSON object.',
    'only_scene_component_format_version_1_is_supported': 'Only scene component format version 1 is supported.',
    'package_type_must_be_background_or_card': 'package_type must be background or card.',
    'expected_a_a_package': 'Expected a {a} package.',
    'the_package_id_must_use_lowercase_letters_numbers_dots_dashes_or_underscores': 'The package id must use lowercase letters, numbers, dots, dashes, or underscores.',
    'native_renderer_is_reserved_for_bundled_chi_rho_studio_components': 'native_renderer is reserved for bundled Chi Rho Studio components.',
    'background_and_card_page_scripts_are_not_supported_use_a_canvas_worker_for_background_javascript': 'Background and Card page scripts are not supported. Use a Canvas worker for Background JavaScript.',
    'background_and_card_host_page_rendering_is_not_supported_use_render_mode_html_css_or_worker_script': 'Background and Card host-page rendering is not supported. Use render_mode: html_css or worker_script.',
    'background_and_card_packages_require_render_mode_html_css_for_script_free_decorations_or_worker_script_for_canvas_backgrounds': 'Background and Card packages require render_mode: html_css for script-free decorations, or worker_script for Canvas Backgrounds.',
    'experimental_worker_backgrounds_cannot_include_host_css_fragments_or_page_scripts': 'Experimental worker backgrounds cannot include host CSS, fragments, or page scripts.',
    'the_package_must_include_a_css_stylesheet': 'The package must include a CSS stylesheet.',
    'title_cannot_be_empty': 'Title cannot be empty.',
    'the_imported_image_id_is_invalid': 'The imported image id is invalid.',
    'copy_names_must_contain_1_to_160_characters': 'Copy names must contain 1 to 160 characters.',
    'this_is_a_a_package_not_a_b_package': 'This is a {a} package, not a {b} package.',
    'a_scene_component_with_id_a_is_already_installed': 'A scene component with id {a} is already installed.',
    'html_fragments_may_not_contain_scripts_inline_event_handlers_or_javascript_urls_declare_javascript_in_the_manifest_script_field_so_the_installer_can_warn_the_user': 'HTML fragments may not contain scripts, inline event handlers, or javascript: URLs. Declare JavaScript in the manifest script field so the installer can warn the user.',
    'image_destination_escapes_the_installed_library': 'Image destination escapes the installed library.',
    'an_image_asset_already_exists_for_a': 'An image asset already exists for {a}.',
    'image_title_cannot_be_empty': 'Image title cannot be empty.',
    'the_package_must_contain_manifest_json': 'The package must contain manifest.json.',
    'the_new_package_id_must_use_lowercase_letters_numbers_dots_dashes_or_underscores_and_must_not_match_a_bundled_id': 'The new package id must use lowercase letters, numbers, dots, dashes, or underscores and must not match a bundled id.',
    'a_user_installed_package_cannot_replace_a_bundled_component_id': 'A user-installed package cannot replace a bundled component id.',
    'the_package_contains_an_unsafe_path': 'The package contains an unsafe path.',
    'the_expanded_package_may_not_exceed_100_mb': 'The expanded package may not exceed 100 MB.',
    'hidden_top_level_package_paths_are_not_allowed': 'Hidden top-level package paths are not allowed.',
    'previous_scene_metadata_retained_at_a': 'Previous scene metadata retained at {a}',
    'executable_or_native_code_files_are_not_allowed_a': 'Executable or native-code files are not allowed: {a}',
    'unsupported_package_asset_type_a': 'Unsupported package asset type: {a}',
    'package_rights_document_too_large': 'Package rights document is too large: {a}',
    'invalid_visual_id': 'invalid visual id',
    'html_package_entry_outside_package': 'HTML package entry is outside the HTML package',
    'html_package_references_local_files_outside_the_package_include_those_files_in_the_zip_and_use_relative_paths': 'HTML package references local files outside the package. Include those files in the ZIP and use relative paths.',
    'html_package_references_files_missing_from_the_package_include_those_files_in_the_zip_and_use_relative_paths': 'HTML package references files missing from the package. Include those files in the ZIP and use relative paths.',
    'html_package_references_web_hosted_files_include_those_files_in_the_zip_and_use_relative_paths': 'HTML package references web-hosted files. Include those files in the ZIP and use relative paths.',
    'invalid_a_path': 'Invalid {a} path',
    'choose_an_html_scene_outside_the_destination_media_library_folder': 'Choose an HTML scene outside the destination Media library folder.',
    'choose_an_html_scene_zip_package': 'Choose an HTML scene ZIP package',
    'the_html_scene_package_is_not_a_valid_zip_archive': 'The HTML scene package is not a valid ZIP archive',
    'html_scene_package_contains_no_files': 'HTML scene package contains no files',
    'html_scene_package_entry_file_could_not_be_found': 'HTML scene package entry file could not be found',
    'html_scene_package_contains_an_unsafe_path': 'HTML scene package contains an unsafe path',
    'html_scene_package_may_not_contain_symbolic_links': 'HTML scene package may not contain symbolic links',
    'encrypted_html_scene_packages_are_not_supported': 'Encrypted HTML scene packages are not supported',
    'html_scene_package_contains_too_many_files': 'HTML scene package contains too many files',
    'html_scene_package_is_too_large_to_import': 'HTML scene package is too large to import',
    'html_scene_package_has_multiple_index_entry_files': 'HTML scene package has multiple index entry files',
    'html_scene_package_contains_duplicate_paths': 'HTML scene package contains duplicate paths',
    'html_scene_package_could_not_be_extracted': 'HTML scene package could not be extracted',
    'html_scene_package_must_contain_a_root_level_html_entry_file': 'HTML scene package must contain a root-level HTML entry file',
    'html_scene_package_has_multiple_possible_html_entry_files_name_the_intended_entry_index_html': 'HTML scene package has multiple possible HTML entry files; name the intended entry index.html',
    'package_source_id_must_be_2_128_lowercase_letters_numbers_dots_dashes_or_underscores': 'Package source ID must be 2-128 lowercase letters, numbers, dots, dashes or underscores.',
    'unsupported_package_source_kind': 'Unsupported package source kind.',
    'invalid_package_source_version': 'Invalid package source version.',
    'invalid_package_source_name': 'Invalid package source name.',
    'installed_package_target_must_be_a_regular_directory': 'Installed package target must be a regular directory.',
    'the_package_is_already_installed': 'The package is already installed.',
    'installed_package_target_changed_during_preparation': 'Installed package target changed during preparation.',
    'the_package_was_installed_during_preparation': 'The package was installed during preparation.',
    'package_restore_failed_previous_package_retained_at_a': 'Package restore failed; previous package retained at {a}',
    'crs_scene_json_must_be_a_regular_file': 'crs-scene.json must be a regular file.',
    'crs_scene_json_must_contain_a_json_object': 'crs-scene.json must contain a JSON object.',
    'crs_scene_json_has_an_unsupported_schema': 'crs-scene.json has an unsupported schema.',
    'crs_scene_json_version_must_be_an_integer': 'crs-scene.json version must be an integer.',
    'crs_scene_json_version_a_is_not_supported': 'crs-scene.json version {a} is not supported.',
    'crs_scene_json_package_version_must_be_a_non_empty_string_of_at_most_64_characters': 'crs-scene.json package_version must be a non-empty string of at most 64 characters.',
    'duration_estimate_must_be_true_or_false': 'duration_estimate must be true or false.',
    'settled_preview_must_be_true_or_false': 'settled_preview must be true or false.',
    'crs_scene_json_uses_must_be_an_array': 'crs-scene.json uses must be an array.',
    'crs_scene_json_controls_must_be_an_array': 'crs-scene.json controls must be an array.',
    'crs_scene_json_uses_entries_must_be_non_empty_strings': 'crs-scene.json uses entries must be non-empty strings.',
    'crs_scene_json_contains_duplicate_uses_entry_a': 'crs-scene.json contains duplicate uses entry: {a}',
    'crs_scene_group_has_invalid_child_controls': 'CRS scene group has invalid child controls.',
    'crs_scene_control_a_has_an_invalid_repeatable_definition': 'CRS scene control {a} has an invalid repeatable definition.',
    'crs_scene_control_a_has_an_invalid_repeatable_default': 'CRS scene control {a} has an invalid repeatable default.',
    'crs_scene_image_control_a_must_contain_an_empty_value_or_a_managed_user_assets_html_scene_assets_url': 'CRS scene image control {a} must contain an empty value or a managed /user-assets/html-scene-assets/ URL.',
    'crs_scene_audio_control_a_must_contain_an_empty_value_or_a_managed_user_assets_html_scene_assets_url': 'CRS scene audio control {a} must contain an empty value or a managed /user-assets/html-scene-assets/ URL.',
    'crs_scene_control_a_has_no_declared_choices': 'CRS scene control {a} has no declared choices.',
    'crs_scene_control_a_has_no_available_theme_source': 'CRS scene control {a} has no available Theme source.',
    'crs_scene_control_a_has_unsupported_type_b': 'CRS scene control {a} has unsupported type: {b}',
    'crs_scene_control_a_has_an_invalid_numeric_range': 'CRS scene control {a} has an invalid numeric range.',
    'a_must_be_a_non_empty_string': '{a} must be a non-empty string.',
    'a_must_be_a_finite_number': '{a} must be a finite number.',
    'visible_when_must_be_a_json_object': 'visible_when must be a JSON object.',
    'visible_when_has_unsupported_properties_a': 'visible_when has unsupported properties: {a}',
    'visible_when_control_must_name_a_valid_control_id': 'visible_when control must name a valid control id.',
    'visible_when_must_contain_exactly_one_of_equals_or_not_equals': 'visible_when must contain exactly one of equals or not_equals.',
    'visible_when_controller_a_must_be_a_choice_checkbox_or_audio_presence_control_empty_string': 'visible_when controller {a} must be a choice, checkbox, or audio presence control (empty string).',
    'theme_themes_must_be_an_array': 'theme themes must be an array.',
    'controls_must_be_an_array': 'controls must be an array.',
    'default_item_a_must_be_an_object': 'default item {a} must be an object.',
    'default_item_a_contains_unsupported_fields_b': 'default item {a} contains unsupported fields: {b}',
    'entries_must_be_json_objects': 'entries must be JSON objects.',
    'unsupported_type_a': 'unsupported type: {a}',
    'id_must_start_with_a_letter_and_contain_only_letters_numbers_or': "id must start with a letter and contain only letters, numbers, '.', '_' or '-'.",
    'duplicate_control_id': 'duplicate control id.',
    'unsupported_properties_a': 'unsupported properties: {a}',
    'theme_override_is_only_supported_inside_repeatable_rows': 'theme_override is only supported inside repeatable rows.',
    'only_one_theme_control_is_allowed_per_scene': 'only one theme control is allowed per scene.',
    'visible_when_a_must_be_a_string_or_boolean': 'visible_when {a} must be a string or boolean.',
    'visible_when_may_not_reference_the_control_itself': 'visible_when may not reference the control itself.',
    'visible_when_control_must_name_a_sibling_in_the_same_controls_array': 'visible_when control must name a sibling in the same controls array.',
    'theme_entries_must_be_json_objects': 'theme entries must be JSON objects.',
    'theme_entry_has_unsupported_properties_a': 'theme entry has unsupported properties: {a}',
    'theme_id_must_start_with_a_letter_and_contain_only_letters_numbers_or': "theme id must start with a letter and contain only letters, numbers, '.', '_' or '-'.",
    'duplicate_theme_id_a': 'duplicate theme id: {a}',
    'default_item_a_field_b_image_must_be_empty': 'default item {a} field {b} image must be empty.',
    'default_item_a_field_b_audio_must_be_empty': 'default item {a} field {b} audio must be empty.',
    'group_a_controls_must_be_a_non_empty_array': 'group {a}: controls must be a non-empty array.',
    'group_a_unsupported_properties_b': 'group {a}: unsupported properties: {b}',
    'help_must_be_a_string_of_at_most_4000_characters': 'help must be a string of at most 4000 characters.',
    'min_items_must_be_a_non_negative_integer': 'min_items must be a non-negative integer.',
    'max_items_must_be_an_integer_from_1_through_100': 'max_items must be an integer from 1 through 100.',
    'min_items_must_not_exceed_max_items': 'min_items must not exceed max_items.',
    'controls_must_be_a_non_empty_array': 'controls must be a non-empty array.',
    'max_items_by_control_must_name_a_choice_with_matching_options': 'max_items_by control must name a choice with matching options.',
    'visible_when_a_must_match_one_declared_option_of_choice_control_b': 'visible_when {a} must match one declared option of choice control {b}.',
    'visible_when_a_must_be_true_or_false_for_checkbox_control_b': 'visible_when {a} must be true or false for checkbox control {b}.',
    'default_item_a_field_b_must_be_a_string': 'default item {a} field {b} must be a string.',
    'max_items_by_needs_control_and_values': 'max_items_by needs control and values.',
    'preview_focus_must_be_true_or_false': 'preview_focus must be true or false.',
    'repeatable_rows_currently_support_only_text_multiline_markdown_image_checkbox_choice_slider_and_spinbox_controls': 'repeatable rows currently support only text, multiline, markdown, image, checkbox, choice, slider, and spinbox controls.',
    'inherit_on_insert_must_be_an_array': 'inherit_on_insert must be an array.',
    'repeatable_default_must_be_an_array': 'repeatable default must be an array.',
    'repeatable_default_item_count_must_be_within_min_items_and_max_items': 'repeatable default item count must be within min_items and max_items.',
    'default_item_a_field_b_must_be_true_or_false': 'default item {a} field {b} must be true or false.',
    'max_items_by_values_must_be_between_min_items_and_max_items': 'max_items_by values must be between min_items and max_items.',
    'inherit_on_insert_entries_must_be_non_empty_strings': 'inherit_on_insert entries must be non-empty strings.',
    'inherit_on_insert_entry_a_must_name_a_direct_repeatable_child_control': 'inherit_on_insert entry {a} must name a direct repeatable child control.',
    'inherit_on_insert_contains_duplicate_child_id_a': 'inherit_on_insert contains duplicate child id: {a}',
    'a_placeholder_must_be_a_string': '{a} placeholder must be a string.',
    'church_identity_must_be_true_or_false': 'church_identity must be true or false.',
    'a_default_must_be_a_string': '{a} default must be a string.',
    'image_controls_cannot_declare_a_default_operator_selected_images_belong_to_the_local_crs_workspace': 'image controls cannot declare a default; operator-selected images belong to the local CRS workspace.',
    'default_item_a_field_b_must_match_one_declared_option': 'default item {a} field {b} must match one declared option.',
    'text_format_must_be_duration_without_church_identity': 'text format must be duration, without church_identity.',
    'contrast_map_must_be_a_boolean': 'contrast_map must be a boolean.',
    'audio_controls_cannot_declare_a_default_operator_selected_audio_belongs_to_the_local_crs_workspace': 'audio controls cannot declare a default; operator-selected audio belongs to the local CRS workspace.',
    'default_item_a_field_b_must_name_a_theme_or_inherit': 'default item {a} field {b} must name a Theme or inherit.',
    'repeatable_child_a_uses_unsupported_type_b': 'repeatable child {a} uses unsupported type: {b}',
    'default_item_a_field_b_must_be_within_its_declared_range': 'default item {a} field {b} must be within its declared range.',
    'checkbox_default_must_be_true_or_false': 'checkbox default must be true or false.',
    'choice_presentation_must_be_a_string': 'choice presentation must be a string.',
    'choice_presentation_must_be_dropdown_or_radio': 'choice presentation must be dropdown or radio.',
    'choice_options_must_be_a_non_empty_array': 'choice options must be a non-empty array.',
    'duplicate_choice_option_a': 'duplicate choice option: {a}',
    'choice_default_must_be_a_string': 'choice default must be a string.',
    'choice_default_must_match_one_declared_option': 'choice default must match one declared option.',
    'allow_crs_themes_must_be_true_or_false': 'allow_crs_themes must be true or false.',
    'theme_control_must_declare_html_themes_allow_crs_themes_or_both': 'theme control must declare HTML themes, allow CRS Themes, or both.',
    'theme_default_must_be_a_string': 'theme default must be a string.',
    'theme_default_must_name_a_declared_html_theme_crs_media_or_inherit_for_a_row_override': 'theme default must name a declared HTML theme, crs:media, or inherit for a row override.',
    'max_must_be_greater_than_min': 'max must be greater than min.',
    'step_must_be_greater_than_zero': 'step must be greater than zero.',
    'default_must_be_within_min_and_max': 'default must be within min and max.',
    'file_is_not_a_zip_file': 'File is not a zip file',
    'bad_magic_number_for_central_directory': 'Bad magic number for central directory',
    'truncated_central_directory': 'Truncated central directory',
    'bad_offset_for_central_directory': 'Bad offset for central directory',
    'the_selected_media_file_could_not_be_found': 'The selected media file could not be found',
    'choose_video_or_image_for_a_file_import': 'Choose video or image for a file import',
    'unsupported_a_file_b': 'Unsupported {a} file: {b}',
    'invalid_media_item': 'Invalid media item',
    'media_item_is_missing_an_id': 'Media item is missing an ID',
    'unsupported_media_kind_a': 'Unsupported media kind: {a}',
    'media_item_source_must_be_an_object': 'Media item source must be an object',
    'unsupported_media_source_a': 'Unsupported media source: {a}',
    'managed_media_record_is_missing_its_source_path': 'Managed Media record is missing its source path',
    'managed_html_media_root_does_not_match_its_media_id': 'Managed HTML Media root does not match its Media ID',
    'could_not_restore_local_html_security_approvals': 'Could not restore local HTML security approvals',
    'could_not_remember_local_html_security_approvals': 'Could not remember local HTML security approvals',
    'unsupported_media_library_format': 'Unsupported media library format',
    'unsupported_media_library_schema': 'Unsupported media library schema',
    'media_library_items_must_be_a_list': 'Media library items must be a list',
    'html_media_requires_a_root_and_entry_point': 'HTML media requires a root and entry point',
    'file_media_requires_a_relative_path': 'File media requires a relative path',
    'invalid_managed_media_record': 'Invalid managed Media record',
    'managed_media_record_source_is_outside_its_owned_item_root': 'Managed Media record source is outside its owned item root',
    'media_path_escapes_the_portable_workspace': 'Media path escapes the portable workspace',
}

_EXACT_MESSAGES = {text: key for key, text in MESSAGE_TEMPLATES.items() if "{" not in text}
