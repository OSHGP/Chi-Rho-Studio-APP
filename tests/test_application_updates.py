"""Simulate GitHub responses and exercise the manual Help action offscreen."""

from io import BytesIO
import json
from pathlib import Path
from string import Formatter
from threading import Event, get_ident
from time import monotonic
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from chi_rho_studio import __version__, application_updates as updates
from chi_rho_studio.download import DownloadCancelled, DownloadHTTPError, DownloadTooLarge
from test_bible_queue_followup import BibleQueueFixture


def release(tag, *, prerelease=False, draft=False):
    return {
        "tag_name": tag, "prerelease": prerelease, "draft": draft,
        "html_url": "https://not-the-project.invalid/release",
    }


class UpdateDiscoveryTests(unittest.TestCase):
    def check(self, installed, *entries):
        with patch.object(updates, "read_download", return_value=json.dumps(entries).encode()):
            return updates.check_application_update(installed, deadline=monotonic() + 10)

    def test_prerelease_order_and_stable_promotion(self):
        entries = [
            release("v0.16.0-alpha.10", prerelease=True),
            release("v0.16.0-alpha.2", prerelease=True),
            release("v0.16.0-alpha", prerelease=True),
        ]
        self.assertEqual(self.check("0.16.0-alpha.1", *entries).tag, "v0.16.0-alpha.10")
        self.assertEqual(self.check("0.16.0-alpha.10", *entries).status, "current")
        for tag in ("v0.16.0-alpha.2a", "v0.16.0-beta", "v0.16.0"):
            entries.append(release(tag, prerelease=tag != "v0.16.0"))
            self.assertEqual(self.check("0.16.0-alpha.1", *entries).tag, tag)

    def test_stable_skips_prereleases_and_compares_numeric_components(self):
        result = self.check(
            "0.9.9", release("0.9.10"), release("0.10.0"), release("0.9.100"),
            release("2.0.0-rc.1"), release("3.0.0", prerelease=True),
        )
        self.assertEqual(result, updates.UpdateCheckResult("available", "0.10.0"))

    def test_drafts_malformed_tags_and_nonrelease_entries_are_ignored(self):
        result = self.check(
            "0.15.1jp", release("9.0.0", draft=True), release("9.01.0"), release("9.0.0-01"),
            release("9.0"), release("9.0.1jp"), release("9.0.0-"), release("9.0.0<script>"),
            release("9.0.0+" + "a/.."), release(None), None, {"tag_name": "v9.0.0"},
            release("v0.16.0-alpha.1", prerelease=True),
        )
        self.assertEqual(result, updates.UpdateCheckResult("available", "v0.16.0-alpha.1"))

    def test_build_metadata_does_not_change_precedence_and_url_is_official(self):
        result = self.check("0.16.0+local", release("v0.16.0+build.2"))
        self.assertEqual(result.status, "current")
        self.assertEqual(result.version, "0.16.0+build.2")
        self.assertEqual(result.release_url, updates.RELEASES_PAGE + "/tag/v0.16.0%2Bbuild.2")
        self.assertEqual(self.check("0.16.1", release("0.16.0")).status, "current")

    def test_empty_or_filtered_results_and_unknown_installed_version(self):
        for entries in ((), (release("1.0.0-rc.1", prerelease=True),)):
            with self.subTest(entries=entries):
                self.assertEqual(self.check("0.16.0", *entries).status, "no_releases")
        with patch.object(updates, "read_download") as request:
            self.assertEqual(updates.check_application_update("unknown", deadline=monotonic() + 10).status,
                             "unknown_installed")
            request.assert_not_called()

    def test_fixed_api_request_and_pagination(self):
        pages = [json.dumps([release("0.16.0")] * updates.PAGE_SIZE), json.dumps([release("1.0.0")])]
        with patch.object(updates, "read_download", side_effect=pages) as request:
            result = updates.check_application_update("0.15.0", deadline=monotonic() + 10)
            self.assertEqual(result.tag, "1.0.0")
            self.assertEqual(request.call_count, 2)
            for page, call in enumerate(request.call_args_list, 1):
                self.assertEqual(call.args, (f"{updates.RELEASES_API}?per_page=100&page={page}",))
                self.assertEqual(call.kwargs["headers"]["Accept"], "application/vnd.github+json")
                self.assertNotIn("Authorization", call.kwargs["headers"])
                self.assertNotIn("0.15.0", str(call.kwargs["headers"]))
                self.assertGreater(call.kwargs["timeout"], 0)
                self.assertLessEqual(call.kwargs["timeout"], 10)
                self.assertEqual(call.kwargs["maximum_bytes"], updates.MAX_PAGE_BYTES)
        with patch.object(updates, "MAX_PAGES", 1), patch.object(updates, "read_download", return_value=pages[0]):
            self.assertEqual(updates.check_application_update("0.15.0", deadline=monotonic() + 10).status,
                             "incomplete")

    def test_malformed_responses(self):
        for body in (b"", b"{}", b"<!doctype html>", b"\xff", json.dumps([None] * 101).encode()):
            with self.subTest(body=body), patch.object(updates, "read_download", return_value=body):
                self.assertEqual(updates.check_application_update("0.15.0", deadline=monotonic() + 10).status,
                                 "invalid_response")

    def test_http_and_transport_failures(self):
        for error, status in (
            (HTTPError(updates.RELEASES_API, 404, "Not Found", {}, BytesIO()), "unavailable"),
            (HTTPError(updates.RELEASES_API, 403, "Forbidden", {"X-RateLimit-Remaining": "0"}, BytesIO()),
             "rate_limited"),
            (DownloadHTTPError(403, {"retry-after": "60"}), "rate_limited"),
            (DownloadHTTPError(429, {}), "rate_limited"),
            (DownloadHTTPError(403, {}), "forbidden"),
            (DownloadHTTPError(500, {}), "connection_error"),
            (URLError(OSError("offline")), "connection_error"),
            (URLError(TimeoutError()), "timeout"),
            (TimeoutError(), "timeout"),
            (DownloadTooLarge(), "invalid_response"),
            (DownloadCancelled(), "cancelled"),
        ):
            with self.subTest(error=error), patch.object(updates, "read_download", side_effect=error):
                self.assertEqual(updates.check_application_update("0.15.0", deadline=monotonic() + 10).status, status)

    def test_expired_deadline_skips_network_and_discards_response_at_expiry(self):
        with patch.object(updates, "read_download") as request:
            self.assertEqual(updates.check_application_update("0.15.0", deadline=monotonic() - 1).status, "timeout")
            request.assert_not_called()
        with patch.object(updates, "read_download", return_value=b"[]"), patch.object(
            updates, "monotonic", side_effect=[1, 10],
        ):
            self.assertEqual(updates.check_application_update("0.15.0", deadline=10).status, "timeout")

    def test_english_and_russian_update_placeholders_match(self):
        locale_dir = Path(__file__).resolve().parents[1] / "locales"
        en, ru = [json.loads((locale_dir / f"{code}.json").read_text(encoding="utf-8"))
                  for code in ("en-US", "ru-RU")]
        en_keys, ru_keys = en["application_updates"], ru["application_updates"]
        self.assertEqual(en_keys.keys(), ru_keys.keys())
        self.assertEqual(en["menu"]["check_for_updates"], "Check for Updates…")
        self.assertEqual(ru["menu"]["check_for_updates"], "Проверить обновления…")
        for key in en_keys:
            self.assertTrue(ru_keys[key])
            with self.subTest(key=key):
                self.assertCountEqual(
                    [name for _, name, _, _ in Formatter().parse(en_keys[key]) if name is not None],
                    [name for _, name, _, _ in Formatter().parse(ru_keys[key]) if name is not None],
                )


class UpdateHelpTests(BibleQueueFixture):
    def wait_for(self, condition):
        deadline = monotonic() + 5
        while not condition():
            self.assertLess(monotonic(), deadline)
            QTest.qWait(20)

    def test_help_order_and_manual_request_completes_on_gui_thread(self):
        w = self.window
        menu = next(action.menu() for action in w.menuBar().actions() if action.text() == "&Help")
        self.assertEqual(
            [None if action.isSeparator() else action.text() for action in menu.actions()],
            ["Project Repository", "Additional Content", None, "Check for Updates…",
             None, "Licenses && Notices", "About"],
        )
        release_worker = Event()
        worker_started = Event()
        report = Mock(side_effect=lambda _result: self.assertEqual(get_ident(), gui_thread))
        gui_thread = get_ident()
        result = updates.UpdateCheckResult("no_releases")

        def check(*_args, **_kwargs):
            worker_started.set()
            release_worker.wait(5)
            return result

        with patch("chi_rho_studio.main_window.check_application_update", side_effect=check) as request, patch.object(
            w, "_report_application_update", report,
        ):
            request.assert_not_called()
            try:
                w._check_updates_action.trigger()
                self.assertTrue(worker_started.wait(2))
                self.assertFalse(w._check_updates_action.isEnabled())
                w.check_for_application_updates()
                request.assert_called_once()
                report.assert_not_called()
            finally:
                release_worker.set()
            self.wait_for(lambda: w._check_updates_action.isEnabled())
            report.assert_called_once_with(result)

    def test_timeout_reports_once_and_releases_action_after_late_result(self):
        w = self.window
        release_worker = Event()

        def check(*_args, **_kwargs):
            release_worker.wait(5)
            return updates.UpdateCheckResult("available", "v0.16.0-alpha.1")

        with patch("chi_rho_studio.main_window.CHECK_TIMEOUT", 1), patch(
            "chi_rho_studio.main_window.check_application_update", side_effect=check,
        ), patch.object(w, "_report_application_update") as report:
            try:
                w._check_updates_action.trigger()
                self.wait_for(lambda: report.called)
                self.assertFalse(w._check_updates_action.isEnabled())
                report.assert_called_once_with(updates.UpdateCheckResult("timeout"))
            finally:
                release_worker.set()
            self.wait_for(lambda: w._check_updates_action.isEnabled())
            report.assert_called_once()

    def test_result_dialog_shows_versions_and_opens_browser_on_request(self):
        w = self.window
        with patch("chi_rho_studio.main_window.QDesktopServices.openUrl", return_value=True) as open_url:
            w._report_application_update(updates.UpdateCheckResult("available", "v0.16.0-alpha.10"))
            box = w.findChild(QMessageBox)
            self.assertTrue(box.isVisible())
            self.assertIn(__version__, box.informativeText())
            self.assertIn("0.16.0-alpha.10", box.informativeText())
            open_url.assert_not_called()
            button = next(button for button in box.buttons() if button.text() == "Open Releases Page")
            button.click()
            open_url.assert_called_once()
            self.assertEqual(open_url.call_args.args[0].toString(), updates.RELEASES_PAGE + "/tag/v0.16.0-alpha.10")
