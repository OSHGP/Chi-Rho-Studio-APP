"""Accepted release palettes and lossless previous-Harvest workspace migration."""
import copy
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('theme_data_under_test', ROOT/'chi_rho_studio/theme_data.py')
themes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(themes)

class HarvestMigrationTests(unittest.TestCase):
    def test_fresh_workspace_uses_new_builtins_without_previous_copy(self):
        settings = {}
        self.assertIs(themes.migrate_harvest_settings(settings), settings)
        library = themes.merged_theme_library(None)
        for key, name in [('harvest','Wheat Harvest'),('crimson','Crimson'),('olive_harvest','Olive Harvest')]:
            self.assertEqual(library[key]['name'], name)
            self.assertTrue(library[key]['built_in'])
            for color in themes.THEME_COLOR_KEYS:
                self.assertRegex(library[key][color], r'^#[0-9A-F]{6}$')
        self.assertNotIn('harvest_previous',library)
        self.assertEqual(library['crimson']['card_background'],'#FFFCF5')
        self.assertEqual(library['harvest']['card_background'],'#FFF3D8')
        self.assertEqual(library['olive_harvest']['card_background'],'#F5F2DC')

    def test_previous_palette_and_all_assignments_survive_round_trip(self):
        settings = {'theme_profiles': {'harvest':dict(themes.PREVIOUS_HARVEST)},
                    'active_theme':'harvest', 'theme_assignments':dict.fromkeys(
                        ['bible','hymn','announcement','presentation','idle'],'harvest')}
        before=copy.deepcopy(settings)
        result=themes.migrate_harvest_settings(settings)
        self.assertEqual(settings,before)
        self.assertEqual(result['active_theme'],'harvest_previous')
        self.assertEqual(set(result['theme_assignments'].values()),{'harvest_previous'})
        library=themes.merged_theme_library(result['theme_profiles'])
        for key in themes.THEME_COLOR_KEYS+themes.FONT_KEYS:
            self.assertEqual(library['harvest_previous'][key],themes.PREVIOUS_HARVEST[key])
        self.assertFalse(library['harvest_previous']['built_in'])
        result['theme_profiles']=library
        self.assertEqual(themes.migrate_harvest_settings(result),result)
        self.assertEqual(set(themes.merged_theme_library(library)),set(library))

    def test_edited_old_harvest_and_unrelated_custom_copy_are_preserved(self):
        old={**themes.PREVIOUS_HARVEST,'text_primary':'#ABCDEF','name':'My Harvest'}
        unrelated={**themes.PREVIOUS_HARVEST,'id':'harvest_previous','name':'Keep me','primary':'#123456'}
        settings={'theme_profiles':{'harvest':old,'harvest_previous':unrelated},
                  'theme_assignments':{'hymn':'harvest','bible':'sanctuary'}}
        result=themes.migrate_harvest_settings(settings)
        self.assertEqual(result['theme_assignments']['hymn'],'harvest_previous_2')
        self.assertEqual(result['theme_assignments']['bible'],'sanctuary')
        self.assertEqual(result['theme_profiles']['harvest_previous'],unrelated)
        self.assertEqual(result['theme_profiles']['harvest_previous_2']['text_primary'],'#ABCDEF')
        self.assertEqual(result['theme_profiles']['harvest_previous_2']['name'],'My Harvest')

    def test_missing_profile_with_old_reference_recovers_previous_palette(self):
        result=themes.migrate_harvest_settings({'theme_assignments':{'hymn':'harvest'}})
        self.assertEqual(result['theme_assignments']['hymn'],'harvest_previous')
        self.assertEqual(result['theme_profiles']['harvest_previous']['card_background'],'#3B2C21')

    def test_new_harvest_selection_is_not_migrated_back(self):
        settings={'theme_profiles':themes.merged_theme_library(None),'theme_assignments':{'hymn':'harvest'}}
        self.assertIs(themes.migrate_harvest_settings(settings),settings)

    def test_identical_preserved_copy_is_reused(self):
        result=themes.migrate_harvest_settings({'theme_assignments':{'hymn':'harvest'}})
        result['theme_profiles']['harvest']=dict(themes.PREVIOUS_HARVEST)
        result['theme_assignments']['hymn']='harvest'
        again=themes.migrate_harvest_settings(result)
        self.assertEqual(again['theme_assignments']['hymn'],'harvest_previous')
        self.assertNotIn('harvest_previous_2',again['theme_profiles'])

class NewThemeCollisionTests(unittest.TestCase):
    def test_custom_ids_and_assignments_survive_new_builtin_names(self):
        for key in ('crimson','olive_harvest'):
            saved={**themes.PREVIOUS_HARVEST,'id':key,'name':'My colors','built_in':False}
            settings={'theme_profiles':{key:saved},'active_theme':key,'theme_assignments':{'hymn':key}}
            before=copy.deepcopy(settings)
            result=themes.migrate_theme_settings(settings)
            self.assertEqual(settings,before)
            custom=key+'_custom'
            self.assertEqual(result['active_theme'],custom)
            self.assertEqual(result['theme_assignments']['hymn'],custom)
            self.assertEqual(result['theme_profiles'][custom]['card_background'],saved['card_background'])
            self.assertEqual(themes.migrate_theme_settings(result),result)

    def test_new_library_is_stable_and_has_no_extra_copies(self):
        settings={'theme_profiles':themes.merged_theme_library(None)}
        self.assertEqual(themes.migrate_theme_settings(settings),settings)

if __name__=='__main__':unittest.main()
