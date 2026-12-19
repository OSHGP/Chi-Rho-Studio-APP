"""Foreground eligibility and best-effort activation contract."""
import os
import unittest
from unittest.mock import Mock, patch

from chi_rho_studio import windows_foreground as foreground


class ForegroundTests(unittest.TestCase):
    def test_lock_info_supported_shapes(self):
        for info in ((54321, "host", "CRS"), (True, 54321, "host", "CRS")):
            self.assertEqual(foreground.lock_owner_pid(Mock(getLockInfo=Mock(return_value=info))), 54321)

    def test_invalid_lock_info_does_not_grant_any_process(self):
        for info in (None, (), (False, 123, "", ""), (0, "", ""),
                     (-1, "", ""), (0xffffffff, "", ""), ("123", "", "")):
            with self.subTest(info=info):
                lock = Mock(getLockInfo=Mock(return_value=info))
                self.assertIsNone(foreground.lock_owner_pid(lock))

    def test_grants_only_identified_operator(self):
        pid = 54321 if os.getpid() != 54321 else 54322
        lock = Mock(getLockInfo=Mock(return_value=(True, pid, "host", "CRS")))
        api = Mock()
        api.AllowSetForegroundWindow.return_value = 1
        with patch.object(foreground.sys, "platform", "win32"), patch.object(foreground, "_user32", return_value=api):
            self.assertTrue(foreground.grant_foreground_to_owner(lock))
        api.AllowSetForegroundWindow.assert_called_once_with(pid)

    def test_foreground_denial_and_api_failure_are_nonfatal(self):
        lock = Mock(getLockInfo=Mock(return_value=(54321, "host", "CRS")))
        api = Mock()
        api.AllowSetForegroundWindow.return_value = 0
        with patch.object(foreground.sys, "platform", "win32"):
            with patch.object(foreground, "_user32", return_value=api):
                self.assertFalse(foreground.grant_foreground_to_owner(lock))
            with patch.object(foreground, "_user32", side_effect=OSError("unavailable")):
                self.assertFalse(foreground.grant_foreground_to_owner(lock))

    def test_native_activation_uses_operator_handle(self):
        window = Mock(winId=Mock(return_value=0x123456789))
        api = Mock()
        api.SetForegroundWindow.return_value = 1
        with patch.object(foreground.sys, "platform", "win32"), patch.object(foreground, "_user32", return_value=api):
            self.assertTrue(foreground.activate_native_window(window))
            api.SetForegroundWindow.return_value = 0
            self.assertFalse(foreground.activate_native_window(window))
        self.assertEqual(api.SetForegroundWindow.call_count, 2)
        api.SetForegroundWindow.assert_called_with(0x123456789)

    def test_linux_never_touches_windows_api_or_widget_handle(self):
        lock = Mock()
        window = Mock()
        with patch.object(foreground.sys, "platform", "linux"), patch.object(foreground, "_user32") as api:
            self.assertFalse(foreground.grant_foreground_to_owner(lock))
            self.assertFalse(foreground.activate_native_window(window))
        api.assert_not_called()
        window.winId.assert_not_called()
        lock.getLockInfo.assert_not_called()


if __name__ == "__main__":
    unittest.main()
