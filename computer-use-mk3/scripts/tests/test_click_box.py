"""The rectangle CLI targets the midpoint and rejects unsafe boxes."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import computer_use
import frame_tracker


def args(*extra):
    return computer_use._build_parser().parse_args(["click-box", *extra])


@pytest.fixture(autouse=True)
def valid_target_and_observation(monkeypatch):
    target_info = {
        "hwnd": 17,
        "pid": 42,
        "exe_path": r"C:\Apps\browser.exe",
        "create_time": 1000.0,
        "rect": [0, 0, 800, 600],
        "size": [800, 600],
    }
    meta = frame_tracker.FrameMetadata(
        frame_id="mock-click-box-frame",
        hwnd=17,
        pid=42,
        exe_path=r"C:\Apps\browser.exe",
        create_time=1000.0,
        rect=(0, 0, 800, 600),
        size=(800, 600),
        timestamp=1001.0,
    )
    monkeypatch.setattr(computer_use, "_resolve", lambda _: dict(target_info))
    monkeypatch.setattr(computer_use, "_window_info", lambda _: dict(target_info))
    monkeypatch.setattr(frame_tracker, "get_active_frame", lambda hwnd: meta if hwnd == 17 else None)
    monkeypatch.setattr(frame_tracker, "clear_active_frame", lambda hwnd: None)


def test_valid_box_uses_center_and_verified_hwnd(monkeypatch):
    calls = []
    monkeypatch.setattr(computer_use, "click_coords", lambda x, y, **kw: calls.append((x, y, kw)) or (x, y))
    computer_use._dispatch(args("--hwnd", "17", "--box", "204", "307", "712", "353"))
    assert calls == [(457, 329, {"hwnd": 17, "relative": True, "button": "left", "hold": 0.05})]


@pytest.mark.parametrize("box", [(0, 0, 0, 10), (-1, 0, 3, 3), (0, 0, 801, 10), (0, 10, 2, 601)])
def test_invalid_box_never_delivers_input(monkeypatch, box):
    monkeypatch.setattr(computer_use, "click_coords", lambda *a, **kw: pytest.fail("input sent"))
    with pytest.raises(ValueError, match="Box must"):
        computer_use._dispatch(args("--hwnd", "17", "--box", *(str(n) for n in box)))


def test_missing_selector_rejected_before_input(monkeypatch):
    monkeypatch.setattr(computer_use, "click_coords", lambda *a, **kw: pytest.fail("input sent"))
    with pytest.raises(ValueError, match="window selector"):
        computer_use._dispatch(args("--box", "0", "0", "20", "20"))
