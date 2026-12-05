"""An input exception is not evidence that no input reached the application."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import computer_use
import frame_tracker


@pytest.mark.parametrize("failure,delivery", [("during_input", "UNKNOWN"), ("after_input", "DELIVERED")])
def test_operational_error_preserves_input_uncertainty(monkeypatch, tmp_path, capsys, failure, delivery):
    target = dict(hwnd=17, pid=42, exe_path=r"C:\Apps\browser.exe", create_time=1234.5,
                  rect=[100, 200, 900, 800], size=[800, 600])
    monkeypatch.setattr(sys, "argv", ["computer_use", "click", "--hwnd", "17", "--x", "200", "--y", "200", "--json"])
    monkeypatch.setattr(computer_use, "_window_info", lambda _: target)
    monkeypatch.setattr(frame_tracker, "clear_active_frame", lambda _: None)
    monkeypatch.setattr(computer_use, "capture_window_isolated", lambda *a, **k: True)

    def action():
        if failure == "during_input":
            raise RuntimeError("Input failed after possible partial delivery")

    def metadata_failure(*a, **k):
        raise OSError("Metadata write failed after input was delivered")

    monkeypatch.setattr(frame_tracker, "save_frame_metadata", metadata_failure)

    def dispatch(args):
        args.after_screenshot = str(tmp_path / "after.png") if failure == "after_input" else None
        computer_use._execute_with_after_screenshot(args, target, action)

    monkeypatch.setattr(computer_use, "_dispatch", dispatch)
    assert computer_use.main() == 1
    result = json.loads(capsys.readouterr().out)
    assert result["input_delivery"] == delivery
    assert result["ui_outcome"] == "UNKNOWN", "Delivery errors do not establish that UI effects were absent"
