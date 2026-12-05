"""Contracts for frame-bound CLI actions, error preservation, and preview generation."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import computer_use
import frame_tracker
import target_session
from target_session import TargetSession


def test_target_session_click_box_dispatches_center_and_validates(monkeypatch, tmp_path):
    target_data = {
        "hwnd": 100,
        "pid": 200,
        "exe_path": r"C:\test\app.exe",
        "create_time": 1000.0,
        "rect": [0, 0, 800, 600],
    }
    monkeypatch.setattr(target_session.backend, "_window_info", lambda _: dict(target_data))
    monkeypatch.setattr(target_session.backend, "assert_window_identity", lambda *a, **k: None)
    monkeypatch.setattr(target_session.backend, "_assert_foreground", lambda _: None)

    shot = tmp_path / "shot.png"
    Image.new("RGB", (800, 600), "white").save(shot)
    monkeypatch.setattr(target_session.backend, "capture_window_isolated", lambda h, p, **k: True)

    session = TargetSession(dict(target_data))
    session.calibrate(shot)

    clicks = []
    monkeypatch.setattr(target_session.input_actions, "click_coords", lambda x, y, **kw: clicks.append((x, y)) or (x, y))

    # Box (100, 200, 300, 400) -> center (199, 299)
    session.click_box(100, 200, 300, 400)
    assert clicks == [(199, 299)]

    # Out of bounds box
    with pytest.raises(ValueError, match="calibrated dimensions"):
        session.click_box(700, 500, 900, 700)


def test_cli_click_box_with_frame_rejects_diverged_geometry(monkeypatch, tmp_path):
    shot = tmp_path / "obs.png"
    Image.new("RGB", (800, 600), "white").save(shot)
    meta = frame_tracker.FrameMetadata(
        frame_id="frame-1",
        hwnd=55,
        pid=66,
        exe_path=r"C:\Apps\test.exe",
        create_time=500.0,
        rect=(0, 0, 800, 600),
        size=(800, 600),
        timestamp=501.0,
    )
    frame_tracker.save_frame_metadata(shot, meta)

    # Current window has resized to 1024x768
    monkeypatch.setattr(computer_use, "_resolve", lambda _: {
        "hwnd": 55, "pid": 66, "exe_path": r"C:\Apps\test.exe", "create_time": 500.0,
        "size": [1024, 768], "rect": [0, 0, 1024, 768]
    })
    monkeypatch.setattr(computer_use, "click_coords", lambda *a, **k: pytest.fail("Must not inject click"))

    parser = computer_use._build_parser()
    args = parser.parse_args(["click-box", "--hwnd", "55", "--box", "10", "10", "50", "50", "--frame", str(shot)])

    with pytest.raises(RuntimeError, match="Window .* changed"):
        computer_use._dispatch(args)


def test_cli_click_with_after_screenshot_retains_error_on_input_failure(monkeypatch, tmp_path):
    shot = tmp_path / "obs.png"
    Image.new("RGB", (800, 600), "white").save(shot)
    meta = frame_tracker.FrameMetadata(
        frame_id="frame-123",
        hwnd=123,
        pid=456,
        exe_path=r"C:\test.exe",
        create_time=100.0,
        rect=(0, 0, 800, 600),
        size=(800, 600),
        timestamp=101.0,
    )
    frame_tracker.save_frame_metadata(shot, meta)
    frame_tracker.record_active_frame(meta)

    after_shot = tmp_path / "after.png"
    monkeypatch.setattr(computer_use, "_resolve", lambda _: {
        "hwnd": 123, "pid": 456, "exe_path": r"C:\test.exe", "create_time": 100.0,
        "size": [800, 600], "rect": [0, 0, 800, 600]
    })
    monkeypatch.setattr(computer_use, "_window_info", lambda _: {
        "hwnd": 123, "pid": 456, "exe_path": r"C:\test.exe", "create_time": 100.0,
        "size": [800, 600], "rect": [0, 0, 800, 600]
    })
    captured = []

    def mock_capture(hwnd, out_p, **kw):
        captured.append((hwnd, str(out_p)))
        return True

    monkeypatch.setattr(computer_use, "capture_window_isolated", mock_capture)

    def failing_click(*a, **kw):
        raise RuntimeError("Screen point (100, 100) is covered by another window")

    monkeypatch.setattr(computer_use, "click_coords", failing_click)

    parser = computer_use._build_parser()
    args = parser.parse_args(["click", "--hwnd", "123", "--x", "100", "--y", "100", "--after-screenshot", str(after_shot)])

    with pytest.raises(RuntimeError, match="covered by another window"):
        computer_use._dispatch(args)

    # Ensure the diagnostic screenshot was captured despite the click failure
    assert len(captured) == 1
    assert captured[0] == (123, str(after_shot))


def test_cli_click_box_preview_creates_visual_artifact(monkeypatch, tmp_path):
    shot = tmp_path / "obs.png"
    Image.new("RGB", (800, 600), "white").save(shot)
    meta = frame_tracker.FrameMetadata(
        frame_id="frame-preview",
        hwnd=88,
        pid=99,
        exe_path=r"C:\Apps\test.exe",
        create_time=500.0,
        rect=(0, 0, 800, 600),
        size=(800, 600),
        timestamp=501.0,
    )
    frame_tracker.save_frame_metadata(shot, meta)
    preview_out = tmp_path / "preview.png"

    monkeypatch.setattr(computer_use, "_resolve", lambda _: {
        "hwnd": 88, "pid": 99, "exe_path": r"C:\Apps\test.exe", "create_time": 500.0,
        "size": [800, 600], "rect": [0, 0, 800, 600]
    })
    clicks = []
    monkeypatch.setattr(computer_use, "click_coords", lambda x, y, **k: clicks.append((x, y)) or (x, y))

    parser = computer_use._build_parser()
    args = parser.parse_args([
        "click-box", "--hwnd", "88", "--box", "100", "150", "200", "250",
        "--frame", str(shot), "--preview", str(preview_out)
    ])

    computer_use._dispatch(args)
    assert len(clicks) == 1
    assert preview_out.exists()
    with Image.open(preview_out) as p_img:
        assert p_img.size == (800, 600)
