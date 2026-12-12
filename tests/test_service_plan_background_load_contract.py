from pathlib import Path


def main() -> None:
    source = (Path(__file__).resolve().parents[1] / "chi_rho_studio" / "main_window.py").read_text(encoding="utf-8")

    assert "def _read_service_plan_in_background(" in source
    loader = source.split("def _read_service_plan_in_background(", 1)[1].split("def new_service_plan_from_template", 1)[0]
    assert "QEventLoop()" in loader
    assert "threading.Thread(" in loader
    assert "read_service_plan(" in loader
    assert "progress=progress_callback" in loader
    assert "progress_callback = record_progress if dialog is not None else None" in loader
    assert "class ServicePlanOpenProgressDialog(ServicePlanProgressDialog)" in source

    assert "self._read_service_plan_in_background(path)" in source
    assert "ServicePlanSaveProgressDialog" in source
    assert "signals.progress.connect(dialog.update_progress)" in source

    print("Service Plan background-load UI contract tests passed.")


if __name__ == "__main__":
    main()
