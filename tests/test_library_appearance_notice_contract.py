"""Run production notice/navigation methods against real Qt widgets."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import ast
import json
import unittest
from pathlib import Path
from PySide6.QtWidgets import (QApplication, QWidget, QFrame, QHBoxLayout,
    QLabel, QPushButton, QLineEdit, QTreeWidget, QTreeWidgetItem,
    QTreeWidgetItemIterator, QStackedWidget)

ROOT = Path(__file__).resolve().parents[1]
source = ast.parse((ROOT / 'chi_rho_studio/main_window.py').read_text())
settings = next(n for n in source.body if isinstance(n, ast.ClassDef) and n.name == 'SettingsDialog')
names = {'_library_appearance_version', '_library_appearance_notice',
         '_refresh_library_appearance_notice', '_review_library_appearance'}
production = ast.ClassDef(name='Harness', bases=[ast.Name(id='QWidget',ctx=ast.Load())],
    keywords=[], body=[n for n in settings.body if isinstance(n,ast.FunctionDef) and n.name in names], decorator_list=[])
exec(compile(ast.fix_missing_locations(ast.Module(body=[production],type_ignores=[])), 'production notice methods', 'exec'))
def library_content_version(databases,kind):
    return tuple(db.version for db in databases if db is not None)
class Database:
    def __init__(self): self.version=1
class Editor:
    def __init__(self, kind, version):
        self.style = {'card_size': 'auto_height',
                      'card_auto_height_basis': json.dumps(['content-layout-v3', version, kind, {}, 'Sans Serif', None])}
    def values(self): return dict(self.style)
class Translator:
    def tr(self,key,fallback): return fallback
app=QApplication.instance() or QApplication([])

class LibraryNotice(unittest.TestCase):
    def make(self):
        h=Harness(); self.addCleanup(h.deleteLater)
        h.translator=Translator(); h.database=Database(); h.guest_database=Database()
        h.host_hymn_database=Database(); h.guest_hymn_database=None
        h._library_appearance_notices={}; h._library_appearance_versions={}
        h.scene_style_editors={'bible': Editor('bible', [1, 1]), 'hymn': Editor('hymn', [1])}
        h.sidebar_search=QLineEdit(h); h.sidebar_tree=QTreeWidget(h)
        group=QTreeWidgetItem(h.sidebar_tree,['Appearance'])
        h.items={kind:QTreeWidgetItem(group,[kind]) for kind in ('bible','hymn')}
        h._appearance_tree_item_to_page={id(item):kind for kind,item in h.items.items()}
        h.settings_stack=QStackedWidget(h)
        h.settings_stack.addWidget(QWidget()); h.settings_stack.addWidget(QWidget())
        h._appearance_stack_index=1; h._appearance_current_page=''
        h.block_navigation=False
        def navigate(item,previous):
            if h.block_navigation: return
            h._appearance_current_page=h._appearance_tree_item_to_page[id(item)]
            h.settings_stack.setCurrentIndex(1)
        h.sidebar_tree.currentItemChanged.connect(navigate)
        for kind in ('bible','hymn'): h._library_appearance_notice(kind)
        return h
    def test_initial_refresh_unchanged_content_stays_hidden(self):
        h=self.make()
        for kind in ('bible','hymn'):
            h._refresh_library_appearance_notice(kind)
            self.assertTrue(h._library_appearance_notices[kind].isHidden())
            self.assertTrue(h._library_appearance_notices[kind].findChild(QLabel).wordWrap())
    def test_changes_are_independent_and_review_does_not_acknowledge_other_library(self):
        h=self.make(); h.database.version=2; h.host_hymn_database.version=2
        for kind in ('bible','hymn'): h._refresh_library_appearance_notice(kind)
        h.sidebar_search.setText('filter')
        h._library_appearance_notices['bible'].findChild(QPushButton).click()
        self.assertEqual(h.sidebar_search.text(),'')
        self.assertEqual(h._appearance_current_page,'bible')
        self.assertTrue(h.items['bible'].parent().isExpanded())
        self.assertTrue(h._library_appearance_notices['bible'].isHidden())
        self.assertFalse(h._library_appearance_notices['hymn'].isHidden())
        h.database.version=3; h._refresh_library_appearance_notice('bible')
        self.assertFalse(h._library_appearance_notices['bible'].isHidden())
    def test_blocked_navigation_keeps_notice(self):
        h=self.make(); h.database.version=2; h._refresh_library_appearance_notice('bible')
        h.block_navigation=True; h._review_library_appearance('bible')
        self.assertFalse(h._library_appearance_notices['bible'].isHidden())
    def test_guest_change_triggers_notice(self):
        h=self.make(); h.guest_database.version=2; h._refresh_library_appearance_notice('bible')
        self.assertFalse(h._library_appearance_notices['bible'].isHidden())
    def test_manual_sizes_do_not_show_notice_for_either_library(self):
        for kind in ('bible', 'hymn'):
            for mode in ('automatic', 'custom', 'small', 'medium', 'large'):
                h = self.make()
                h.scene_style_editors[kind].style['card_size'] = mode
                database = h.database if kind == 'bible' else h.host_hymn_database
                database.version = 2
                h._refresh_library_appearance_notice(kind)
                self.assertTrue(h._library_appearance_notices[kind].isHidden(), (kind, mode))
    def test_auto_width_shows_only_its_matching_library_notice(self):
        h = self.make()
        h.scene_style_editors['bible'].style['card_size'] = 'custom'
        h.scene_style_editors['hymn'].style.update(card_size='auto_width',
            card_auto_width_basis=json.dumps(['content-width-v1', [1], 'hymn', {}, 'Sans Serif', None]))
        h.database.version = 2; h.host_hymn_database.version = 2
        for kind in ('bible', 'hymn'): h._refresh_library_appearance_notice(kind)
        self.assertTrue(h._library_appearance_notices['bible'].isHidden())
        self.assertFalse(h._library_appearance_notices['hymn'].isHidden())
    def test_recalculated_content_or_manual_mode_clears_notice(self):
        for mode in ('auto_height', 'auto_width'):
            h = self.make(); axis = 'height' if mode == 'auto_height' else 'width'
            style = h.scene_style_editors['hymn'].style
            style['card_size'] = mode
            style[f'card_auto_{axis}_basis'] = json.dumps(['basis', [1], 'hymn', {}, '', None])
            h.host_hymn_database.version = 2; h._refresh_library_appearance_notice('hymn')
            self.assertFalse(h._library_appearance_notices['hymn'].isHidden())
            style[f'card_auto_{axis}_basis'] = json.dumps(['basis', [2], 'hymn', {}, '', None])
            h._refresh_library_appearance_notice('hymn')
            self.assertTrue(h._library_appearance_notices['hymn'].isHidden())
            h.host_hymn_database.version = 3; h._refresh_library_appearance_notice('hymn')
            self.assertFalse(h._library_appearance_notices['hymn'].isHidden())
            style['card_size'] = 'large'; h._refresh_library_appearance_notice('hymn')
            self.assertTrue(h._library_appearance_notices['hymn'].isHidden())
    def test_returning_to_saved_content_clears_notice(self):
        h = self.make(); h.database.version = 2; h._refresh_library_appearance_notice('bible')
        self.assertFalse(h._library_appearance_notices['bible'].isHidden())
        h.database.version = 1; h._refresh_library_appearance_notice('bible')
        self.assertTrue(h._library_appearance_notices['bible'].isHidden())

    def test_successful_mutation_hooks_and_import_are_present(self):
        for name,kind in [('refresh_bibles','bible'),('_invalidate_appearance_hymn_preview','hymn')]:
            node=next(n for n in settings.body if isinstance(n,ast.FunctionDef) and n.name==name)
            self.assertIn(f"self._refresh_library_appearance_notice('{kind}')",ast.unparse(node))
        imports=[n for n in source.body if isinstance(n,ast.ImportFrom) and n.module=='PySide6.QtWidgets']
        self.assertTrue(any(a.name=='QTreeWidgetItemIterator' for n in imports for a in n.names))

if __name__=='__main__': unittest.main()
