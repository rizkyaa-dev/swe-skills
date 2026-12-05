"""Verified Python sessions reject stale windows without injecting real input."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import target_session
from target_session import CalibrationRequired, TargetChangedError, TargetSession


@pytest.fixture
def window(monkeypatch):
    state = {"hwnd": 123, "pid": 456, "exe_path": r"C:\fixture.exe", "create_time": 1000.25,
             "rect": [10, 20, 410, 320]}
    monkeypatch.setattr(target_session.backend, "_window_info", lambda _: dict(state))
    monkeypatch.setattr(target_session.backend, "same_executable", lambda actual, expected: actual == expected)
    monkeypatch.setattr(target_session.backend, "_assert_foreground", lambda _: None)

    def capture(hwnd, out_path, timeout):
        Path(out_path).write_bytes(b"test capture")
        return True

    monkeypatch.setattr(target_session.backend, "capture_window_isolated", capture)
    return state


@pytest.mark.parametrize("field,replacement", [("pid", 999), ("exe_path", r"C:\other.exe"),
                                               ("create_time", 1001.25)])
def test_identity_change_rejects_input(window, monkeypatch, tmp_path, field, replacement):
    session = TargetSession(dict(window))
    session.calibrate(tmp_path / "baseline.png")
    window[field] = replacement
    calls = []
    monkeypatch.setattr(target_session.input_actions, "click_coords", lambda *args, **kwargs: calls.append(1))
    with pytest.raises(TargetChangedError):
        session.click(20, 30)
    assert calls == []


@pytest.mark.parametrize("field,value", [("pid", None), ("hwnd", False), ("exe_path", ""),
                                        ("create_time", None), ("create_time", float("nan"))])
def test_missing_identity_is_not_downgraded_to_hwnd_only(window, field, value):
    window[field] = value
    with pytest.raises(ValueError):
        TargetSession(window)


def test_input_requires_explicit_calibration(window, monkeypatch):
    calls = []
    monkeypatch.setattr(target_session.input_actions, "click_coords", lambda *args, **kwargs: calls.append(1))
    with pytest.raises(CalibrationRequired):
        TargetSession(window).click(20, 30)
    assert calls == []


def test_geometry_change_invalidates_even_if_window_later_returns(window, tmp_path):
    session = TargetSession(window)
    session.calibrate(tmp_path / "baseline.png")
    original = window["rect"]
    window["rect"] = [20, 30, 420, 330]
    with pytest.raises(CalibrationRequired):
        session.guard()
    window["rect"] = original
    with pytest.raises(CalibrationRequired):
        session.guard()
    session.calibrate(tmp_path / "refreshed.png")
    session.guard()


def test_plain_screenshot_does_not_silently_recalibrate(window, tmp_path):
    session = TargetSession(window)
    session.screenshot(tmp_path / "observation.png")
    with pytest.raises(CalibrationRequired):
        session.guard()


def test_activation_requires_new_baseline(window, tmp_path, monkeypatch):
    session = TargetSession(window)
    session.calibrate(tmp_path / "baseline.png")
    monkeypatch.setattr(target_session.backend, "activate_window", lambda *args, **kwargs: None)
    session.activate()
    with pytest.raises(CalibrationRequired):
        session.guard()


def test_focus_change_rejects_input(window, tmp_path, monkeypatch):
    session = TargetSession(window)
    session.calibrate(tmp_path / "baseline.png")

    def lost_focus(_):
        raise RuntimeError("keyboard focus moved to popup")

    monkeypatch.setattr(target_session.backend, "_assert_foreground", lost_focus)
    monkeypatch.setattr(target_session.input_actions, "send_hotkey", lambda *args, **kwargs: pytest.fail("no input"))
    with pytest.raises(RuntimeError, match="popup"):
        session.hotkey("enter")


def test_click_binds_original_hwnd_and_relative_coordinates(window, tmp_path, monkeypatch):
    session = TargetSession(window)
    session.calibrate(tmp_path / "baseline.png")
    calls = []

    def click(x, y, **kwargs):
        calls.append((x, y, kwargs))
        return 30, 50

    monkeypatch.setattr(target_session.input_actions, "click_coords", click)
    assert session.click(20, 30) == (30, 50)
    assert calls[0][2]["hwnd"] == 123 and calls[0][2]["relative"] is True


def test_identity_is_rechecked_after_input(window, tmp_path, monkeypatch):
    session = TargetSession(window)
    session.calibrate(tmp_path / "baseline.png")

    def click(*args, **kwargs):
        window["pid"] = 999

    monkeypatch.setattr(target_session.input_actions, "click_coords", click)
    with pytest.raises(TargetChangedError):
        session.click(20, 30)


def test_input_error_is_preserved_when_post_action_identity_also_fails(window, tmp_path, monkeypatch):
    session = TargetSession(window)
    session.calibrate(tmp_path / "baseline.png")

    def click(*args, **kwargs):
        window["pid"] = 999
        raise OSError("partially delivered input")

    monkeypatch.setattr(target_session.input_actions, "click_coords", click)
    with pytest.raises(OSError, match="partially delivered") as error:
        session.click(20, 30)
    assert "TargetChangedError" in error.value.__notes__[0]


def test_geometry_change_during_capture_cannot_establish_baseline(window, tmp_path, monkeypatch):
    session = TargetSession(window)

    def capture(*args, **kwargs):
        window["rect"] = [20, 30, 420, 330]
        return True

    monkeypatch.setattr(target_session.backend, "capture_window_isolated", capture)
    with pytest.raises(CalibrationRequired, match="moved during"):
        session.calibrate(tmp_path / "baseline.png")
    with pytest.raises(CalibrationRequired):
        session.guard()


def test_failure_capture_does_not_capture_a_reused_window(window, tmp_path, monkeypatch):
    session = TargetSession(dict(window), artifact_dir=tmp_path)
    window["pid"] = 999
    monkeypatch.setattr(target_session.backend, "capture_window_isolated", lambda *args, **kwargs: pytest.fail("wrong window"))
    evidence = session.save_failure(RuntimeError("sensitive message omitted"))
    metadata = json.loads(evidence.read_text(encoding="utf-8"))
    assert metadata["screenshot"] is None and metadata["capture_error_type"] == "TargetChangedError"
    assert metadata["target"]["pid"] == 456
    assert "sensitive" not in evidence.read_text(encoding="utf-8")


def test_failure_capture_is_target_only_and_unique(window, tmp_path):
    session = TargetSession(window, artifact_dir=tmp_path)
    first = session.save_failure(OSError("not logged"))
    second = session.save_failure(OSError("not logged"))
    assert first != second
    metadata = json.loads(first.read_text(encoding="utf-8"))
    assert Path(metadata["screenshot"]).read_bytes() == b"test capture"


def test_attach_requires_selector_and_verifies_current_identity(window, monkeypatch):
    with pytest.raises(ValueError, match="selector"):
        TargetSession.attach()
    monkeypatch.setattr(target_session.backend, "require_window", lambda **kwargs: dict(window))
    assert TargetSession.attach(hwnd=123).identity.pid == 456


def test_no_artifact_directory_means_no_implicit_file_writes(window):
    assert TargetSession(window).save_failure(RuntimeError()) is None
