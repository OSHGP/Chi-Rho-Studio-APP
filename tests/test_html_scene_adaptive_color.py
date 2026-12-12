import unittest
from chi_rho_studio.html_scene_contrast import normalize_image_contrast

URL='/user-assets/html-scene-assets/example/image.png'
def grid():
    return dict(version=1,checksum_sha256='a'*64,width=10,height=10,columns=32,rows=32,luma='80'*1024,alpha='ff'*1024)

class AdaptiveContractTests(unittest.TestCase):
    def test_old_maps_remain_valid(self):
        self.assertNotIn('rgb',normalize_image_contrast({URL:grid()},{'image':URL})[URL])
    def test_rgb_round_trip_and_validation(self):
        g=grid();g['rgb']='12abef'*1024
        self.assertEqual(normalize_image_contrast({URL:g},{'image':URL})[URL],g)
        for bad in ('12abef', 'gg'*3072, 'A'*6144, None, 123):
            with self.subTest(bad=str(bad)[:20]),self.assertRaises(ValueError):
                normalize_image_contrast({URL:{**g,'rgb':bad}},{'image':URL})
    def test_selection_and_unknown_fields_still_rejected(self):
        for maps,controls in [({URL:{**grid(),'rgb':'00'*3072}},{}),({URL:{**grid(),'extra':True}},{'image':URL})]:
            with self.assertRaises(ValueError):normalize_image_contrast(maps,controls)
    def test_native_rgb_matches_actual_image(self):
        try:
            from PySide6.QtGui import QImage,QColor
            from PySide6.QtCore import QBuffer,QByteArray,QIODevice
        except ImportError:self.skipTest('PySide6 required for native decoder check')
        from chi_rho_studio.image_contrast import analyze_image_bytes
        image=QImage(20,10,QImage.Format.Format_RGBA8888);image.fill(QColor('#12abef'))
        data=QByteArray();buffer=QBuffer(data);buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        self.assertTrue(image.save(buffer,'PNG'));buffer.close()
        result=analyze_image_bytes(bytes(data))
        self.assertEqual(result['rgb'],'12abef'*1024)
        self.assertEqual(result['alpha'],'ff'*1024)
        self.assertEqual((result['width'],result['height']),(20,10))
if __name__=='__main__':unittest.main()
