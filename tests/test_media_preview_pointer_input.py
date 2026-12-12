"""Real Qt input and preview lifecycle; replace only the external CEF/audio process."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QEnterEvent, QFocusEvent, QImage, QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from chi_rho_studio import cef_custom_html as cef
from chi_rho_studio.i18n import TranslationManager
from chi_rho_studio.main_window import AppearancePreviewPanel, MediaDetailsDialog

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]


class Session(QObject):
    frameReady = Signal(QImage)
    frameCleared = Signal()
    firstFrameReady = Signal()
    logMessage = Signal(str)
    errorMessage = Signal(str)
    def __init__(self, *, parent=None, **kwargs):
        super().__init__(parent)
        self.width, self.height = 1280, 720
        self.input = []
        self.commands = []
        self.muted = []
        self.stopped = False
    def send_input_command(self, command): self.input.append(command)
    def send_command(self, command): self.commands.append(command)
    def set_audio_muted(self, muted): self.muted.append(muted)
    def set_audio_volume(self, volume): pass
    def warm(self): return True
    def shutdown(self): self.stopped = True
    def show_url(self, url): self.url = url


class Audio(QObject):
    outputDeviceChanged = Signal()
    deviceStatusChanged = Signal()
    device_status = ''
    source = None
    def capture(self, session, source): pass
    def select(self, source, *args, **kwargs): self.source = source
    def set_gain(self, gain): pass
    def release_capture(self, session): pass


class Server:
    url = 'http://127.0.0.1:8765/output'
    def __init__(self): self.serial = 0; self.states = {}; self.closed = []
    def create_settings_preview_channel(self):
        self.serial += 1
        return f'isolated-{self.serial}'
    def set_settings_preview_state(self, token, state): self.states[token] = state
    def close_settings_preview_channel(self, token): self.closed.append(token)


class Manager:
    create_settings_preview_host = cef.CefCustomHtmlManager.create_settings_preview_host
    def __init__(self, folder):
        self.workspace_root = self.application_root = folder
        self.server_url = Server.url
        self._settings_preview_serial = 0
        self._settings_preview_hosts = []
        self.media_preview_audio = Audio()
    def _session_error(self, message): raise AssertionError(message)
    def unregister_settings_preview_host(self, host):
        self._settings_preview_hosts.remove(host)
        host.detach_session(self.media_preview_audio).shutdown()


def frame(host, width=640, height=360):
    host.resize(width, height)
    host.show()
    image = QImage(1280, 720, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.darkBlue)
    host.session.frameReady.emit(image)
    host.session.firstFrameReady.emit()
    APP.processEvents()
    return host.surface


def wheel(surface, position, delta=120):
    event = QWheelEvent(QPointF(*position), QPointF(*position), QPoint(), QPoint(0, delta),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase, False)
    APP.sendEvent(surface, event)


def mouse(surface, kind, position, button, buttons):
    event = QMouseEvent(kind, QPointF(*position), QPointF(*position),
                        button, buttons, Qt.KeyboardModifier.NoModifier)
    APP.sendEvent(surface, event)


class MediaPointerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.patch = patch.object(cef, 'CefCustomHtmlSession', Session)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.manager = Manager(self.folder)

    def host(self, enabled=True):
        host = self.manager.create_settings_preview_host('test', media_pointer_input=enabled)
        self.addCleanup(host.close)
        return host

    def test_wheel_coordinates_scale_and_resize(self):
        host = self.host()
        for width, height in ((640, 360), (960, 540)):
            surface = frame(host, width, height)
            host.session.input.clear()
            wheel(surface, (width/2, height/2))
            wheel(surface, (width/4, height/4), -120)
            self.assertEqual(host.session.input, ['wheel 640 360 0 120 0', 'wheel 320 180 0 -120 0'])

    def test_left_click_and_double_click_reach_only_own_session(self):
        host = self.host()
        other = self.host()
        surface = frame(host)
        host.session.input.clear(); other.session.input.clear()
        QTest.mouseClick(surface, Qt.MouseButton.LeftButton, pos=QPoint(160, 90))
        QTest.mouseDClick(surface, Qt.MouseButton.LeftButton, pos=QPoint(320, 180))
        clicks = [s for s in host.session.input if s.startswith('click ')]
        self.assertEqual(clicks[0], f'click 320 180 1 0 1 {cef.INPUT_LEFT}')
        self.assertEqual(clicks[1], 'click 320 180 1 1 1 0')
        self.assertIn(f'click 640 360 1 0 2 {cef.INPUT_LEFT}', clicks)
        self.assertEqual(other.session.input, [])

    def test_no_image_and_outside_target_do_not_forward_wheel_or_press(self):
        host = self.host()
        host.session.input.clear()
        wheel(host.surface, (30, 30))
        mouse(host.surface, QEvent.Type.MouseButtonPress, (30,30), Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        self.assertEqual(host.session.input, [])
        surface = frame(host)
        surface.set_target_geometry(dict(visible=True, x=320,y=180,width=640,height=360,viewport_width=1280,viewport_height=720))
        host.session.input.clear()
        wheel(surface, (10,10))
        mouse(surface, QEvent.Type.MouseButtonPress, (10,10), Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        self.assertEqual(host.session.input, [])
        wheel(surface, (320,180))
        self.assertEqual(host.session.input, ['wheel 640 360 0 120 0'])

    def test_keys_other_buttons_and_unstarted_drags_are_not_forwarded(self):
        host = self.host(); surface = frame(host)
        host.session.input.clear()
        for button in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseButtonRelease):
                mouse(surface, kind, (100,100), button, button)
        for key in (Qt.Key.Key_A, Qt.Key.Key_Space, Qt.Key.Key_F11, Qt.Key.Key_Escape):
            for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                APP.sendEvent(surface, QKeyEvent(kind,key,Qt.KeyboardModifier.NoModifier))
        mouse(surface,QEvent.Type.MouseMove,(100,100),Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
        self.assertEqual(host.session.input, [])

    def test_left_drag_coordinates_scale_and_stay_in_own_session(self):
        host = self.host()
        other = self.host()
        for width, height in ((640,360), (960,540)):
            with self.subTest(width=width):
                surface = frame(host,width,height)
                host.session.input.clear(); other.session.input.clear()
                mouse(surface,QEvent.Type.MouseButtonPress,(width/4,height/4),Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton)
                mouse(surface,QEvent.Type.MouseMove,(width/2,height/2),Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
                mouse(surface,QEvent.Type.MouseButtonRelease,(width/2,height/2),Qt.MouseButton.LeftButton,Qt.MouseButton.NoButton)
                commands = [c for c in host.session.input if c.startswith(('click ','move '))]
                self.assertEqual(commands,[f'click 320 180 1 0 1 {cef.INPUT_LEFT}',
                                           f'move 640 360 {cef.INPUT_LEFT} 0',
                                           'click 640 360 1 1 1 0'])
                self.assertEqual(other.session.input,[])
                self.assertFalse(surface._left_pressed)

    def test_drag_cannot_start_outside_image_and_release_outside_finishes_once(self):
        host = self.host();surface = frame(host)
        surface.set_target_geometry(dict(visible=True,x=320,y=180,width=640,height=360,viewport_width=1280,viewport_height=720))
        host.session.input.clear()
        mouse(surface,QEvent.Type.MouseButtonPress,(10,10),Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton)
        mouse(surface,QEvent.Type.MouseMove,(320,180),Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
        mouse(surface,QEvent.Type.MouseButtonRelease,(320,180),Qt.MouseButton.LeftButton,Qt.MouseButton.NoButton)
        self.assertEqual(host.session.input,[])
        mouse(surface,QEvent.Type.MouseButtonPress,(320,180),Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton)
        mouse(surface,QEvent.Type.MouseMove,(600,350),Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
        mouse(surface,QEvent.Type.MouseButtonRelease,(600,350),Qt.MouseButton.LeftButton,Qt.MouseButton.NoButton)
        APP.sendEvent(surface,QEvent(QEvent.Type.UngrabMouse))
        releases=[c for c in host.session.input if c.startswith('click ') and c.split()[4]=='1']
        self.assertEqual(releases,['click 640 360 1 1 1 0'])
        self.assertFalse(surface._left_pressed)

    def test_interrupted_drag_releases_once_and_later_drags_work(self):
        for interruption in ('focus','hide','ungrab','frame-clear','lost-release'):
            with self.subTest(interruption=interruption):
                host=self.host();surface=frame(host)
                mouse(surface,QEvent.Type.MouseButtonPress,(160,90),Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton)
                mouse(surface,QEvent.Type.MouseMove,(320,180),Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
                host.session.input.clear()
                if interruption=='focus':APP.sendEvent(surface,QFocusEvent(QEvent.Type.FocusOut))
                elif interruption=='hide':surface.hide()
                elif interruption=='ungrab':APP.sendEvent(surface,QEvent(QEvent.Type.UngrabMouse))
                elif interruption=='frame-clear':host.session.frameCleared.emit()
                else:mouse(surface,QEvent.Type.MouseMove,(320,180),Qt.MouseButton.NoButton,Qt.MouseButton.NoButton)
                surface.cancel_drag()
                releases=[c for c in host.session.input if c.startswith('click ') and c.split()[4]=='1']
                self.assertEqual(releases,['click 640 360 1 1 1 0'])
                self.assertFalse(surface._left_pressed)
                surface=frame(host);host.session.input.clear()
                mouse(surface,QEvent.Type.MouseButtonPress,(160,90),Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton)
                mouse(surface,QEvent.Type.MouseMove,(320,180),Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
                mouse(surface,QEvent.Type.MouseButtonRelease,(320,180),Qt.MouseButton.LeftButton,Qt.MouseButton.NoButton)
                self.assertIn(f'move 640 360 {cef.INPUT_LEFT} 0',host.session.input)
                self.assertFalse(surface._left_pressed)

    def test_leaving_preview_releases_before_browser_leave(self):
        for boundary in ('widget-leave','outside-window','outside-content'):
            with self.subTest(boundary=boundary):
                host=self.host();surface=frame(host)
                if boundary=='outside-content':
                    surface.set_target_geometry(dict(visible=True,x=320,y=180,width=640,height=360,viewport_width=1280,viewport_height=720))
                mouse(surface,QEvent.Type.MouseButtonPress,(320,180),Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton)
                mouse(surface,QEvent.Type.MouseMove,(350,200),Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
                host.session.input.clear()
                if boundary=='widget-leave':APP.sendEvent(surface,QEvent(QEvent.Type.Leave))
                else:
                    outside=(650,370) if boundary=='outside-window' else (20,20)
                    mouse(surface,QEvent.Type.MouseMove,outside,Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
                self.assertFalse(surface._left_pressed)
                commands=host.session.input
                release=next(i for i,c in enumerate(commands) if c.startswith('click ') and c.split()[4]=='1')
                leave=next(i for i,c in enumerate(commands) if c.startswith('move ') and c.endswith(' 1'))
                self.assertLess(release,leave)
                self.assertTrue(commands[release-1].startswith('move '))
                self.assertTrue(commands[release-1].endswith(f' {cef.INPUT_LEFT} 0'))

    def test_release_off_window_and_return_does_not_continue_drag(self):
        host=self.host();surface=frame(host)
        for cycle in range(2):
            with self.subTest(cycle=cycle):
                mouse(surface,QEvent.Type.MouseButtonPress,(160,90),Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton)
                mouse(surface,QEvent.Type.MouseMove,(320,180),Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
                APP.sendEvent(surface,QEvent(QEvent.Type.Leave))
                self.assertFalse(surface._left_pressed)
                # Wayland may not deliver the release made off-window. Return
                # with no release event at all, then move without a button.
                before=len(host.session.input)
                APP.sendEvent(surface,QEnterEvent(QPointF(300,170),QPointF(300,170),QPointF(300,170)))
                mouse(surface,QEvent.Type.MouseMove,(300,170),Qt.MouseButton.NoButton,Qt.MouseButton.NoButton)
                returned=host.session.input[before:]
                self.assertFalse(any(c.startswith('click ') for c in returned))
                self.assertTrue(any(c.startswith('move ') and c.endswith(' 0 0') for c in returned))
                self.assertFalse(surface._left_pressed)

    def test_return_while_still_held_requires_new_press(self):
        host=self.host();surface=frame(host)
        mouse(surface,QEvent.Type.MouseButtonPress,(160,90),Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton)
        mouse(surface,QEvent.Type.MouseMove,(320,180),Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
        APP.sendEvent(surface,QEvent(QEvent.Type.Leave))
        host.session.input.clear()
        mouse(surface,QEvent.Type.MouseMove,(300,170),Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
        mouse(surface,QEvent.Type.MouseButtonRelease,(300,170),Qt.MouseButton.LeftButton,Qt.MouseButton.NoButton)
        self.assertEqual(host.session.input,[])
        mouse(surface,QEvent.Type.MouseButtonPress,(160,90),Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton)
        mouse(surface,QEvent.Type.MouseMove,(320,180),Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
        mouse(surface,QEvent.Type.MouseButtonRelease,(320,180),Qt.MouseButton.LeftButton,Qt.MouseButton.NoButton)
        self.assertIn(f'move 640 360 {cef.INPUT_LEFT} 0',host.session.input)
        self.assertFalse(surface._left_pressed)

    def test_ordinary_settings_host_remains_passive_by_default(self):
        host = self.manager.create_settings_preview_host('ordinary')
        self.addCleanup(host.close)
        surface = frame(host)
        self.assertFalse(surface.interactive)
        self.assertTrue(surface.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        self.assertIsNone(surface.command_sink)
        host.session.input.clear()
        wheel(surface,(100,100))
        QTest.mouseClick(surface, Qt.MouseButton.LeftButton, pos=QPoint(100,100))
        self.assertEqual(host.session.input, [])

    def test_main_preview_surface_keeps_existing_full_input(self):
        commands = []
        surface = cef.CefCustomHtmlSurface(interactive=True,command_sink=commands.append)
        self.addCleanup(surface.close)
        surface.resize(640,360)
        image=QImage(1280,720,QImage.Format.Format_RGB32);image.fill(Qt.GlobalColor.blue)
        surface.set_image(image)
        surface.set_target_geometry(dict(visible=True,x=0,y=0,width=1280,height=720,viewport_width=1280,viewport_height=720))
        surface.show();APP.processEvents();commands.clear()
        mouse(surface,QEvent.Type.MouseMove,(100,100),Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
        mouse(surface,QEvent.Type.MouseButtonPress,(100,100),Qt.MouseButton.RightButton,Qt.MouseButton.RightButton)
        APP.sendEvent(surface,QKeyEvent(QEvent.Type.KeyPress,Qt.Key.Key_A,Qt.KeyboardModifier.NoModifier,'a'))
        self.assertTrue(any(s.startswith('move ') and s.endswith(f'{cef.INPUT_LEFT} 0') for s in commands))
        self.assertTrue(any(s.startswith('click ') and s.split()[3]=='3' for s in commands))
        self.assertTrue(any(s.startswith('key ') for s in commands))

    def test_shutdown_and_detach_disconnect_pointer_sink(self):
        for detach in (False,True):
            with self.subTest(detach=detach):
                host = self.host();surface=frame(host)
                mouse(surface,QEvent.Type.MouseButtonPress,(160,90),Qt.MouseButton.LeftButton,Qt.MouseButton.LeftButton)
                mouse(surface,QEvent.Type.MouseMove,(320,180),Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton)
                host.session.input.clear()
                if detach:host.detach_session(self.manager.media_preview_audio)
                else:host.shutdown()
                self.assertEqual([c for c in host.session.input if c.startswith('click ')],['click 640 360 1 1 1 0'])
                self.assertFalse(surface._left_pressed)
                host.session.input.clear()
                wheel(surface,(100,100))
                QTest.mouseClick(surface,Qt.MouseButton.LeftButton,pos=QPoint(100,100))
                self.assertEqual(host.session.input,[])
                self.assertIsNone(surface.command_sink)

    def test_panel_default_and_opt_in_survive_restart(self):
        for enabled in (False,True):
            with self.subTest(enabled=enabled):
                server=Server()
                panel=AppearancePreviewPanel(server,self.manager,TranslationManager(ROOT/'locales','en-US'),compact=True,media_pointer_input=enabled)
                self.addCleanup(panel.close)
                panel._state_provider=lambda _key:dict(content_type='announcement',media_kind='html')
                panel._ensure_preview()
                old=panel.preview
                self.assertEqual(old.surface.interactive,enabled)
                panel.restart();APP.processEvents()
                self.assertIsNot(panel.preview,old)
                self.assertEqual(panel.preview.surface.interactive,enabled)
                self.assertIsNone(old.surface.command_sink)
                panel.shutdown()
                self.assertIsNone(panel.preview)
                self.assertEqual(len(server.closed),2)

    def test_real_enlarge_handler_enables_input_and_keeps_dialog_keys_audio_and_cleanup(self):
        for locale in ('en-US','ru-RU'):
            with self.subTest(locale=locale):
                server=Server()
                owner=MediaDetailsDialog.__new__(MediaDetailsDialog);QDialog.__init__(owner)
                owner.closeEvent=lambda event:event.accept()
                self.addCleanup(owner.close)
                owner.media={'kind':'html'}
                owner.translator=TranslationManager(ROOT/'locales',locale)
                owner._preview_server=server
                owner._preview_cef_manager=self.manager
                owner._preview_state_provider=lambda:None
                owner.live_preview_panel=None
                owner._live_preview_state=lambda:dict(content_type='announcement',media_kind='html')
                owner._refresh_scene_duration=lambda *args:None
                owner._enlarge_scene_preview();APP.processEvents()
                panel=owner._detached_preview_panel;dialog=owner._detached_preview_dialog
                self.assertTrue(panel.preview.surface.interactive)
                self.assertFalse(panel._preview_audio_enabled)
                self.assertTrue(panel.preview.session.muted[-1])
                self.assertEqual({a.shortcut().toString() for a in dialog.actions()},{'F11','Esc'})
                surface=frame(panel.preview)
                dialog.activateWindow();APP.processEvents()
                QTest.mouseClick(surface,Qt.MouseButton.LeftButton,pos=QPoint(100,100))
                QTest.keyClick(surface,Qt.Key.Key_F11);APP.processEvents()
                self.assertTrue(dialog.isFullScreen())
                QTest.keyClick(surface,Qt.Key.Key_Escape);APP.processEvents()
                self.assertFalse(dialog.isFullScreen())
                self.assertFalse(any(s.startswith('key ') for s in panel.preview.session.input))
                old=panel.preview
                panel.restart();APP.processEvents()
                self.assertTrue(panel.preview.surface.interactive)
                self.assertIsNone(old.surface.command_sink)
                session=panel.preview.session
                dialog.close();APP.processEvents()
                self.assertIsNone(owner._detached_preview_panel)
                self.assertIsNone(owner._detached_preview_dialog)
                self.assertTrue(session.stopped)
                self.assertEqual(len(server.closed),2)
                owner.close()


if __name__=='__main__':unittest.main()
