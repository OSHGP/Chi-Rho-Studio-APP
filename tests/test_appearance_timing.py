import os
import unittest
from unittest.mock import patch

from chi_rho_studio.appearance_timing import AppearanceTiming


class TimingTests(unittest.TestCase):
    def test_disabled_does_not_read_clock_emit_or_queue(self):
        with patch.dict(os.environ, {"CRS_PROFILE_APPEARANCE": "0"}), \
                patch("chi_rho_studio.appearance_timing.perf_counter") as clock, \
                patch.object(AppearanceTiming, "_emit") as emit, \
                patch.object(AppearanceTiming, "_queue_report") as queue:
            with AppearanceTiming("apply", "light", queued=True) as timing:
                timing.mark("palette")
            clock.assert_not_called()
            emit.assert_not_called()
            queue.assert_not_called()

    def test_stage_intervals_total_and_queue_origin(self):
        with patch.dict(os.environ, {"CRS_PROFILE_APPEARANCE": "1"}), \
                patch("chi_rho_studio.appearance_timing.perf_counter", side_effect=[1, 1.1, 1.3, 1.4]), \
                patch.object(AppearanceTiming, "_emit") as emit, \
                patch.object(AppearanceTiming, "_queue_report") as queue:
            with AppearanceTiming("apply", "dark", queued=True) as timing:
                timing.mark("style")
                timing.mark("palette")
            record = emit.call_args.args[0]
            self.assertEqual([s["ms"] for s in record["stages"]], [100, 200])
            self.assertEqual(record["total_ms"], 400)
            self.assertTrue(record["success"])
            queue.assert_called_once_with(1.4)

    def test_failure_propagates_and_does_not_schedule_success_callback(self):
        with patch.dict(os.environ, {"CRS_PROFILE_APPEARANCE": "1"}), \
                patch.object(AppearanceTiming, "_emit") as emit, \
                patch.object(AppearanceTiming, "_queue_report") as queue:
            with self.assertRaisesRegex(ValueError, "original"):
                with AppearanceTiming("apply", "dark", queued=True):
                    raise ValueError("original")
            self.assertFalse(emit.call_args.args[0]["success"])
            queue.assert_not_called()

    def test_real_switch_reports_stages_and_deferred_callback(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from chi_rho_studio.application_appearance import apply_application_appearance
        app = QApplication.instance() or QApplication([])
        with patch.dict(os.environ, {"CRS_PROFILE_APPEARANCE": "1"}), \
                patch.object(AppearanceTiming, "_emit") as emit:
            apply_application_appearance(app, "light")
            self.assertEqual(emit.call_count, 1)
            record = emit.call_args.args[0]
            self.assertEqual([s["stage"] for s in record["stages"]],
                ["clear_stylesheet", "replace_style", "build_palette", "apply_palette",
                 "tooltip_build_palette", "tooltip_apply_palette",
                 "tooltip_build_stylesheet", "tooltip_apply_stylesheet",
                 "tooltip_refresh_windows", "tooltip_install_filter"])
            app.processEvents()
            callback = emit.call_args.args[0]
            self.assertEqual(callback["event"], "queued_callback")
            self.assertEqual(record["id"], callback["id"])
            self.assertGreaterEqual(callback["after_return_ms"], 0)


if __name__ == "__main__":
    unittest.main()
