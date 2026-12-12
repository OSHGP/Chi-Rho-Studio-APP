"""Exercise production Settings navigation without constructing media previews."""
from __future__ import annotations
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'chi_rho_studio/main_window.py'

class Item:
    def __init__(self, label, parent=None):
        self.label, self.owner = label, parent
        self.children = []
        self.expanded = self.hidden = False
        if parent: parent.children.append(self)
    def parent(self): return self.owner
    def childCount(self): return len(self.children)
    def child(self, index): return self.children[index]
    def indexOfChild(self, item): return self.children.index(item)
    def text(self, column): return self.label
    def isExpanded(self): return self.expanded
    def setExpanded(self, value): self.expanded = value
    def isHidden(self): return self.hidden
    def setHidden(self, value): self.hidden = value
    def flags(self): return 1

class Tree:
    def __init__(self, roots):
        self.roots, self.current = roots, None
        self.scroll = SimpleNamespace(value=lambda: 0, setValue=lambda value: None)
    def topLevelItemCount(self): return len(self.roots)
    def topLevelItem(self, index): return self.roots[index]
    def indexOfTopLevelItem(self, item): return self.roots.index(item)
    def currentItem(self): return self.current
    def setCurrentItem(self, item): self.current = item
    def verticalScrollBar(self): return self.scroll

def production_navigation():
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'SettingsDialog')
    names = {'navigation_state', '_restore_navigation_state', '_first_selectable_tree_item',
             '_first_visible_child', '_is_top_level_group', '_set_initial_sidebar_expansion',
             '_sidebar_item_clicked', '_filter_sidebar_tree'}
    methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    module = ast.Module(body=[ast.ClassDef(name='Navigation', bases=[], keywords=[], body=methods, decorator_list=[])], type_ignores=[])
    ns = {'QTreeWidgetItem': Item, 'Qt': SimpleNamespace(ItemFlag=SimpleNamespace(ItemIsEnabled=1)),
          'QTimer': SimpleNamespace(singleShot=lambda delay, callback: callback())}
    exec(compile(ast.fix_missing_locations(module), str(SOURCE), 'exec'), ns)
    return ns['Navigation']

class SettingsTreeSessionTests(unittest.TestCase):
    def setUp(self):
        self.nav = production_navigation()()
        self.general = Item('General')
        self.application = Item('Application', self.general)
        self.libraries = Item('Content Libraries')
        self.hymns = Item('Hymns', self.libraries)
        self.appearance = Item('Appearance')
        self.hymn_scene = Item('Hymn Scene', self.appearance)
        self.nav.sidebar_tree = Tree([self.general, self.libraries, self.appearance])
        self.nav._settings_displayed_item = self.application
        self.nav._settings_scroll_areas = {}
        self.nav._appearance_scroll_areas = {}
        self.nav._sidebar_filtering = False
        self.nav._sidebar_search_expansion = None
        self.nav._tree_item_keywords = {}
    def test_first_open_application(self):
        self.nav._set_initial_sidebar_expansion()
        self.assertIs(self.nav._first_selectable_tree_item(), self.application)
        self.assertEqual(self.nav.navigation_state()['expanded_groups'], [0])
    def test_branch_toggle_without_navigation_or_other_collapse(self):
        self.general.setExpanded(True)
        self.nav.sidebar_tree.setCurrentItem(self.libraries)
        self.nav._sidebar_item_clicked(self.libraries, 0)
        self.assertTrue(self.general.isExpanded())
        self.assertTrue(self.libraries.isExpanded())
        self.assertIs(self.nav._settings_displayed_item, self.application)
        self.assertEqual(self.nav.navigation_state()['group_index'], 0)
        self.nav._sidebar_item_clicked(self.libraries, 0)
        self.assertFalse(self.libraries.isExpanded())
        self.assertTrue(self.general.isExpanded())
    def test_child_click_preserves_other_branches(self):
        for root in self.nav.sidebar_tree.roots: root.setExpanded(True)
        self.nav._sidebar_item_clicked(self.hymns, 0)
        self.assertEqual(self.nav.navigation_state()['expanded_groups'], [0, 1, 2])
    def test_reopen_restores_page_and_exact_expansion(self):
        self.libraries.setExpanded(True)
        self.appearance.setExpanded(True)
        self.nav._settings_displayed_item = self.hymns
        self.nav.sidebar_tree.setCurrentItem(self.general)
        state = self.nav.navigation_state()
        self.assertEqual(state['group_index'], 1)
        self.nav._restore_navigation_state(state)
        self.assertIs(self.nav.sidebar_tree.currentItem(), self.hymns)
        self.assertEqual(self.nav.navigation_state()['expanded_groups'], [1, 2])
        state['expanded_groups'] = [2]
        self.nav._restore_navigation_state(state)
        self.assertIs(self.nav.sidebar_tree.currentItem(), self.hymns)
        self.assertFalse(self.libraries.isExpanded())
        self.assertTrue(self.appearance.isExpanded())
    def test_search_clear_and_close_preserve_expansion(self):
        self.libraries.setExpanded(True)
        self.appearance.setExpanded(True)
        self.nav._filter_sidebar_tree('application')
        self.assertTrue(self.general.isExpanded())
        self.assertFalse(self.libraries.isExpanded())
        self.assertEqual(self.nav.navigation_state()['expanded_groups'], [1, 2])
        self.nav._filter_sidebar_tree('hymn')
        self.nav._filter_sidebar_tree('')
        self.assertEqual(self.nav.navigation_state()['expanded_groups'], [1, 2])
        self.assertIsNone(self.nav._sidebar_search_expansion)

if __name__ == '__main__': unittest.main()
