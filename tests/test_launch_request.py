from pathlib import Path
import unittest

from chi_rho_studio.launch_request import (
    MAX_REQUEST_BYTES, decode_request, encode_request, plan_argument,
)


class LaunchRequestTests(unittest.TestCase):
    def test_no_argument_is_activation(self):
        self.assertEqual(plan_argument([]), (None, []))
        self.assertIsNone(decode_request(encode_request(None)))

    def test_unicode_spaces_and_relative_path(self):
        argument = "plans/聖書 Sunday.chirho"
        path, restart = plan_argument(["--other-option", argument])
        self.assertEqual(path, (Path.cwd() / argument))
        self.assertEqual(restart, ["--other-option"])
        self.assertEqual(decode_request(encode_request(path)), path)

    def test_missing_plan_reaches_existing_validator(self):
        path, restart = plan_argument(["missing.CHIRHO"])
        self.assertEqual(path, Path.cwd() / "missing.CHIRHO")
        self.assertEqual(restart, [])

    def test_other_extensions_are_not_open_requests(self):
        for name in ("a.chirho-background", "b.chirho-card", "c.zip"):
            self.assertEqual(plan_argument([name]), (None, [name]))

    def test_multiple_paths_rejected(self):
        with self.assertRaises(ValueError):
            plan_argument(["a.chirho", "b.chirho"])

    def test_malformed_protocol_rejected(self):
        for bad in (
            b"", b"null\n", b"{}\n", b'{"version":true,"path":null}\n',
            b'{"version":2,"path":null}\n',
            b'{"version":1,"path":"relative.chirho"}\n',
            b'{"version":1,"path":21}\n',
            b'{"version":1,"path":null}\n{}\n',
            b"x" * (MAX_REQUEST_BYTES + 1),
        ):
            with self.subTest(bad=bad[:100]), self.assertRaises(ValueError):
                decode_request(bad)
        with self.assertRaises(ValueError):
            decode_request(encode_request(Path.cwd() / "x.chirho-card"))

    def test_newline_in_path_is_framed(self):
        path = Path.cwd() / "a\nb.chirho"
        encoded = encode_request(path)
        self.assertEqual(encoded.count(b"\n"), 1)
        self.assertEqual(decode_request(encoded), path)


if __name__ == "__main__":
    unittest.main()
