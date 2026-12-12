from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

service = (
    ROOT / "chi_rho_studio" / "service_plans.py"
).read_text(encoding="utf-8")

main = (
    ROOT / "chi_rho_studio" / "main_window.py"
).read_text(encoding="utf-8")


def function(source: str, name: str) -> str:
    marker = f"def {name}("
    start = source.index(marker)
    end = source.find("\ndef ", start + len(marker))
    if end < 0:
        end = len(source)
    return source[start:end]


loader = function(service, "load_service_plan")

assert "restore_media: bool = True" in loader
assert "if not restore_media:" in loader
assert "if media_library is None:" in loader

# Scripture Only must skip the Media occurrence before a MediaLibrary is
# required. Ordinary no-Media plans therefore remain valid with
# media_library=None.
assert (
    loader.index("if not restore_media:")
    < loader.index("if media_library is None:")
)
assert 'item.pop("portable_media_asset", None)' in loader

skip = loader.index("if not restore_media:")
match = loader.index("_existing_media_matches_asset(")
import_file = loader.index("media_library.import_packaged_file(")
import_html = loader.index("media_library.import_packaged_html(")

assert skip < match
assert skip < import_file
assert skip < import_html

marker = "    def _read_service_plan_in_background("
start = main.index(marker)
end = main.find("\n    def ", start + len(marker))
reader = main[start:end]

assert "restore_media: bool = True" in reader
assert "restore_media=restore_media" in reader
assert "worker_media_library" in reader

guest_marker = "    def _open_guest_service_plan_path("
start = main.index(guest_marker)
end = main.find("\n    def ", start + len(guest_marker))
guest = main[start:end]

assert 'restore_media=(mode == "full")' in guest
assert 'if mode == "scripture" and item_type != "bible":' in guest

print("Service Plan no-Media-restore contract tests passed.")
