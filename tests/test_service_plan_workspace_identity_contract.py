from __future__ import annotations

import json
import tempfile
import uuid
import zipfile
from pathlib import Path

from chi_rho_studio.service_plans import (
    load_service_plan,
    read_service_plan_info,
    save_service_plan,
)
from chi_rho_studio.workspace import (
    WORKSPACE_FORMAT,
    WORKSPACE_VERSION,
    WorkspaceManager,
)

ROOT = Path(__file__).resolve().parents[1]
MAIN = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


# New workspace: stable UUID.
with tempfile.TemporaryDirectory() as temp:
    app = Path(temp) / "app"
    app.mkdir()

    first = WorkspaceManager(app)
    first.open()

    workspace_id = first.workspace_id
    assert str(uuid.UUID(workspace_id)) == workspace_id

    second = WorkspaceManager(app)
    second.open()
    assert second.workspace_id == workspace_id


# Existing pre-release workspace: UUID added once.
with tempfile.TemporaryDirectory() as temp:
    app = Path(temp) / "app"
    root = app / "workspace"
    root.mkdir(parents=True)

    marker = root / "workspace.json"
    marker.write_text(
        json.dumps({
            "format": WORKSPACE_FORMAT,
            "version": WORKSPACE_VERSION,
            "name": "Development Workspace",
        }),
        encoding="utf-8",
    )

    manager = WorkspaceManager(app)
    manager.open()

    generated = manager.workspace_id
    assert str(uuid.UUID(generated)) == generated

    payload = json.loads(marker.read_text(encoding="utf-8"))
    assert payload["workspace_id"] == generated


# Service Plan ownership round-trip.
with tempfile.TemporaryDirectory() as temp:
    path = Path(temp) / "owned.chirho"
    owner = str(uuid.uuid4())

    save_service_plan(
        path,
        name="Owned Plan",
        queue=[],
        app_version="test",
        media_library=None,
        owner_workspace_id=owner,
    )

    info = read_service_plan_info(path)
    assert info["owner_workspace_id"] == owner

    loaded = load_service_plan(path, media_library=None)
    assert loaded["owner_workspace_id"] == owner

    with zipfile.ZipFile(path, "r") as archive:
        manifest = json.loads(
            archive.read("manifest.json").decode("utf-8")
        )
    assert manifest["owner_workspace_id"] == owner


# Pre-release plan without identity remains readable.
with tempfile.TemporaryDirectory() as temp:
    path = Path(temp) / "old-development-plan.chirho"

    save_service_plan(
        path,
        name="Old Development Plan",
        queue=[],
        app_version="test",
        media_library=None,
    )

    assert read_service_plan_info(path)["owner_workspace_id"] == ""


# MainWindow save/open contract.
assert "read_service_plan_info," in MAIN
writer = MAIN.split(
    "def _write_current_service_plan",
    1,
)[1].split(
    "\n    def ",
    1,
)[0]

assert "owner_workspace_id=(" in writer
assert "self.workspace.workspace_id" in writer
assert "owner_workspace_id is None" in writer
assert "else str(owner_workspace_id).strip()" in writer
assert "owner_workspace_id != self.workspace.workspace_id" in MAIN

start = MAIN.index(
    "# Read only the manifest first. A foreign Service Plan"
)
end = MAIN.index(
    "result, error = self._read_service_plan_in_background(path)",
    start,
)

routing = MAIN[start:end]
assert "read_service_plan_info(path)" in routing
assert "_open_guest_service_plan_path(" in routing

print("Service Plan workspace identity contract tests passed.")
