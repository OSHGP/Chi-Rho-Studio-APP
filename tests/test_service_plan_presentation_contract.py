from pathlib import Path
import json
import tempfile
import zipfile

from chi_rho_studio.service_plans import (
    load_service_plan,
    save_service_plan,
)

ROOT = Path(__file__).resolve().parents[1]
main_source = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def function(name: str) -> str:
    marker = f"    def {name}("
    start = main_source.index(marker)
    end = main_source.find(
        "\n    def ",
        start + len(marker),
    )
    if end < 0:
        end = len(main_source)
    return main_source[start:end]


snapshot = function("_service_plan_presentation_snapshot")

for key in (
    "default_bible",
    "display_mode",
    "parallel_translation",
    "parallel_layout",
    "scroll_mode",
    "context_opacity",
    "presentation_matte",
    "scene_styles",
    "front_scene_image_selections",
    "presentation_aspect_ratio",
    "presentation_appearance",
    "theme_profiles",
    "active_theme",
    "theme_assignments",
):
    assert f'"{key}"' in snapshot

# Machine/operator/private settings must remain workspace-owned.
for excluded in (
    "obs_password",
    "obs_host",
    "obs_port",
    "obs_auto_connect",
    "keyboard_shortcuts",
    "startup_mode",
    "session_queue_mode",
    "startup_service_plan",
    "quick_output_slots",
    "function_button_group_sizes",
    "obs_transparent_scene",
    "obs_transparent_transition",
    "obs_transparent_transition_duration",
    "obs_idle_scene",
    "obs_idle_transition",
    "obs_idle_transition_duration",
):
    assert f'"{excluded}"' not in snapshot

for routing_key in (
    "obs_scene",
    "obs_transition",
    "obs_transition_duration",
):
    assert f'style.pop("{routing_key}", None)' in snapshot


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)

    presentation = {
        "default_bible": "KJV",
        "display_mode": "parallel",
        "parallel_translation": "WEB",
        "parallel_layout": "side_by_side",
        "scene_styles": {
            "bible": {
                "background_id": "transparent",
                "card_id": "plain_panel",
            }
        },
        "theme_assignments": {
            "bible": "sanctuary",
        },
    }

    path = root / "portable.chirho"

    save_service_plan(
        path,
        name="Portable Presentation",
        queue=[],
        app_version="test",
        media_library=None,
        presentation=presentation,
        owner_workspace_id="workspace-a",
    )

    with zipfile.ZipFile(path, "r") as archive:
        manifest = json.loads(
            archive.read("manifest.json").decode("utf-8")
        )
        assert manifest["presentation_file"] == "presentation.json"

        payload = json.loads(
            archive.read("presentation.json").decode("utf-8")
        )
        assert payload["format"] == "chi-rho-service-presentation"
        assert payload["schema_version"] == 1
        assert payload["settings"] == presentation

    loaded = load_service_plan(
        path,
        media_library=None,
        restore_media=False,
    )
    assert loaded["presentation"] == presentation

    # Existing plans without presentation.json remain valid.
    old_path = root / "queue-only.chirho"

    save_service_plan(
        old_path,
        name="Queue Only",
        queue=[],
        app_version="test",
        media_library=None,
        owner_workspace_id="workspace-a",
    )

    old_loaded = load_service_plan(
        old_path,
        media_library=None,
        restore_media=False,
    )
    assert old_loaded["presentation"] == {}

print("Service Plan portable presentation contract tests passed.")
