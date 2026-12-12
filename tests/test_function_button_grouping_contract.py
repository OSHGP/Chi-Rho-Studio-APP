from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / 'chi_rho_studio' / 'main_window.py').read_text(encoding='utf-8')
CONTROLS = (ROOT / 'chi_rho_studio' / 'operator_controls.py').read_text(encoding='utf-8')

assert 'MAX_FUNCTION_BUTTONS_PER_GROUP = 11' in CONTROLS
assert 'def normalize_function_button_group_sizes' in CONTROLS
assert 'def function_button_groups_from_sizes' in CONTROLS
assert 'groups.extend([0] * (MAX_QUICK_OUTPUT_SLOTS - len(groups)))' in CONTROLS

assert '"function_button_group_sizes": list(self.function_button_group_sizes)' in MAIN
assert 'settings.get("function_button_group_sizes")' in MAIN
assert 'settings.function_buttons.no_group' in MAIN
assert 'settings.function_buttons.add_group' in MAIN
assert 'settings.function_buttons.remove_group' in MAIN
assert 'self.function_button_group_sizes.append(0)' in MAIN
assert 'self.function_button_group_sizes.pop()' in MAIN

# Moving between groups reorders complete F-key assignments and changes the
# structural boundary sizes; Move Up/Down swaps assignments without moving the
# boundary itself.
assert 'def move_assignment_to_group(index: int, target_group: int)' in MAIN
assert 'moved = assignments.pop(index)' in MAIN
assert 'assignments.insert(insert_at, moved)' in MAIN
assert 'apply_assignment(index, second)' in MAIN
assert 'apply_assignment(other, first)' in MAIN
assert 'update_group_constraints' not in MAIN

# No Group is a real runtime state rather than being silently coerced to Group 1.
assert 'group = max(0, min(4, int(source.get("group", 0))))' in CONTROLS
assert 'if previous_group != group and group > 0:' in CONTROLS

# Expanded Side rail labels every explicit group. Custom names win; otherwise
# the translated Group N fallback is shown. No Group stays unlabeled.
assert 'custom_group_name = self._function_group_names[group - 1].strip()' in CONTROLS
assert 'group_name = custom_group_name or self.translator.tr(' in CONTROLS
assert 'heading = QLabel(group_name, self.expanded_page)' in CONTROLS
assert 'color: palette(text)' in CONTROLS
assert 'if custom_group_name' in CONTROLS
assert 'else str(group)' in CONTROLS
assert 'group_sizes: list[int] | None = None' in CONTROLS
assert 'function_button_groups_from_sizes(' in CONTROLS
assert 'self.function_button_group_sizes,' in MAIN

print('Function Button grouping contract tests passed.')
