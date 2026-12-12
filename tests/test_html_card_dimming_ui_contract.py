import json
import tempfile
import unittest
from pathlib import Path
from test_scene_image_fitting_contract import SceneStyleEditor, PresentationAppearanceEditor, TemplateManager, Translation, QImage, QColor

class HtmlCardDimmingContract(unittest.TestCase):
    def test_scene_and_presentation_disable_dimming_without_clearing_preference(self):
        with tempfile.TemporaryDirectory() as directory:
            bundled=Path(directory)/'bundled'
            for role, identifiers in [('background', ('transparent','gradient')), ('card', ('plain_panel','simple_frame','none'))]:
                for identifier in identifiers:
                    folder=bundled/('backgrounds' if role=='background' else 'cards')/identifier
                    folder.mkdir(parents=True)
                    (folder/'manifest.json').write_text(json.dumps({'id':identifier,'package_type':role,'native_renderer':True,
                        'capabilities':{'automatic_dimming':True}}))
            manager=TemplateManager(Path(directory)/'installed', bundled)
            image=QImage(100,50,QImage.Format.Format_RGB32); image.fill(QColor('blue'))
            imagepath=Path(directory)/'card.png'; image.save(str(imagepath))
            card=manager.import_scene_image(imagepath,'card_image')
            for kind in ('bible','hymn'):
                editor=SceneStyleEditor(kind, {'background_id':'gradient','card_id':'plain_panel','background_auto_dim':True}, manager, Translation(), embedded_preview=False)
                self.assertFalse(editor.background_auto_dim_check.isEnabled())
                self.assertTrue(editor.values()['background_auto_dim'])
                editor.set_values({'background_id':'gradient','card_source':'image','card_image_id':card['id'],'background_auto_dim':True})
                self.assertTrue(editor.background_auto_dim_check.isEnabled())
                self.assertTrue(editor.background_dim_strength_slider.isEnabled())
                # Changing only the card selection must update dimming immediately.
                editor.card_combo.setCurrentIndex(editor.card_combo.findData('card:plain_panel'))
                self.assertFalse(editor.background_auto_dim_check.isEnabled())
                self.assertTrue(editor.values()['background_auto_dim'])
                editor.deleteLater()
            editor=PresentationAppearanceEditor({'background_mode':'fixed','background_id':'gradient','card_mode':'fixed','card_id':'plain_panel','background_auto_dim':True},manager,Translation())
            self.assertFalse(editor.background_auto_dim_check.isEnabled())
            self.assertTrue(editor.values()['background_auto_dim'])
            editor.set_values({'background_mode':'fixed','background_id':'gradient','card_mode':'fixed','card_source':'image','card_image_id':card['id'],'background_auto_dim':True})
            self.assertTrue(editor.background_auto_dim_check.isEnabled())
            self.assertTrue(editor.values()['background_auto_dim'])
            editor.deleteLater()

if __name__=='__main__': unittest.main()
