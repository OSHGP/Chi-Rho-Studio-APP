from __future__ import annotations

from pathlib import Path


source = Path(
    "chi_rho_studio/main_window.py"
).read_text(encoding="utf-8")


assert "html_security_review_status" in source
assert "normalize_html_security_review" in source

assert 'self.html_security_group = QGroupBox(' in source
assert '"HTML Security"' in source

assert '"Enable audio"' in source
assert '"Allow dynamic package-local resource requests"' in source
assert '"Allow external embedded content"' in source
assert '"Local files outside package"' in source
assert '"Allow {directory}"' not in source
assert "self.html_security_local_file_checks" not in source
assert 'approvals["local_file_directories"] = []' in source
assert '"Outside-package resources are blocked.' in source

assert '"External resources"' in source
assert '"Embedded content"' in source
assert '"Blocked behavior"' in source

assert '"File chooser"' in source
assert '"Popup / new window"' in source
assert '"Main-page navigation"' in source

assert "self._load_html_security_controls()" in source
assert "def _html_security_review_values(" in source
assert "def _refresh_html_security_status(" in source
assert "def _load_html_security_controls(" in source

assert '''self.media.get(
                "crs_scene_manifest"
            ),
            dict,''' in source

assert '''"html_security_review": (
                self._html_security_review_values()''' in source

assert "library.update_html_security_review(" in source

# Security 1D remains UI/persistence only. Runtime enforcement and library
# readiness gating belong to later checkpoints.
assert "OnBeforeBrowse" not in source
assert "OnFileDialog" not in source


print("HTML security Media Details UI contract tests passed.")
