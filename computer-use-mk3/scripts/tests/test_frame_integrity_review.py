"""Independent regression contracts for evidence-bound desktop input."""

import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import frame_tracker


def frame():
    return frame_tracker.FrameMetadata(
        frame_id="observed-frame", hwnd=17, pid=42,
        exe_path=r"C:\Apps\browser.exe", create_time=1234.5,
        rect=(100, 200, 900, 800), size=(800, 600), timestamp=1235.0,
    )


def target():
    return dict(hwnd=17, pid=42, exe_path=r"C:\Apps\browser.exe",
                create_time=1234.5, rect=[100, 200, 900, 800], size=[800, 600])


def test_bound_validation_requires_observation():
    with pytest.raises((ValueError, RuntimeError)):
        frame_tracker.validate_frame_alignment(target(), None)


@pytest.mark.parametrize("changed", [
    {"exe_path": r"C:\Other\browser.exe"},
    {"create_time": 5678.0},
    {"rect": [300, 400, 1100, 1000]},
    {"pid": None},
])
def test_frame_rejects_identity_or_origin_changes_even_at_same_size(changed):
    current = target()
    current.update(changed)
    with pytest.raises((ValueError, RuntimeError)):
        frame_tracker.validate_frame_alignment(current, frame())


def test_valid_observation_matches_original_window():
    frame_tracker.validate_frame_alignment(target(), frame())


def test_corrupted_sidecar_cannot_become_invented_identity(tmp_path):
    image = tmp_path / "observation.png"
    Image.new("RGB", (800, 600)).save(image)
    image.with_suffix(".png.meta.json").write_text("{broken-json", encoding="utf-8")
    try:
        loaded = frame_tracker.load_frame_metadata(image)
    except (ValueError, RuntimeError):
        return
    assert loaded is None, "Corrupt evidence must not acquire a fabricated HWND/PID"


def test_replacing_image_without_metadata_refresh_is_rejected(tmp_path):
    image = tmp_path / "observation.png"
    Image.new("RGB", (800, 600), "black").save(image)
    frame_tracker.save_frame_metadata(image, frame())
    Image.new("RGB", (800, 600), "white").save(image)
    try:
        loaded = frame_tracker.load_frame_metadata(image)
    except (ValueError, RuntimeError):
        return
    assert loaded is None, "Metadata must be bound to the captured image bytes"


def test_metadata_write_failure_cannot_establish_calibration(monkeypatch, tmp_path):
    import target_session

    monkeypatch.setattr(target_session.backend, "_window_info", lambda _: target())
    monkeypatch.setattr(target_session.backend, "assert_window_identity", lambda *a, **k: None)

    def capture(hwnd, path, **kwargs):
        Image.new("RGB", (800, 600)).save(path)
        return True

    def fail_metadata(*args, **kwargs):
        raise OSError("Simulated metadata storage failure")

    monkeypatch.setattr(target_session.backend, "capture_window_isolated", capture)
    monkeypatch.setattr(frame_tracker, "save_frame_metadata", fail_metadata)
    session = target_session.TargetSession(target())
    with pytest.raises(OSError, match="metadata storage failure"):
        session.calibrate(tmp_path / "frame.png")
    assert session.active_frame is None
    assert session._baseline is None, "Failed observation must not permit later input"


def test_normal_cli_frame_gate_rejects_missing_active_observation(monkeypatch):
    import computer_use
    from types import SimpleNamespace

    monkeypatch.setattr(frame_tracker, "get_active_frame", lambda _: None)
    with pytest.raises((ValueError, RuntimeError)):
        computer_use._validate_and_bind_frame(SimpleNamespace(frame=None), target())


def test_normal_cli_frame_gate_rejects_replaced_active_image(monkeypatch, tmp_path):
    import computer_use
    from types import SimpleNamespace

    image = tmp_path / "active.png"
    Image.new("RGB", (800, 600), "black").save(image)
    frame_tracker.save_frame_metadata(image, frame())
    active = frame_tracker.load_frame_metadata(image)
    assert active is not None
    monkeypatch.setattr(frame_tracker, "get_active_frame", lambda _: active)
    Image.new("RGB", (800, 600), "white").save(image)
    with pytest.raises((ValueError, RuntimeError)):
        computer_use._validate_and_bind_frame(SimpleNamespace(frame=None), target())


def test_after_capture_updates_frame_for_the_next_action(monkeypatch, tmp_path):
    import computer_use
    from types import SimpleNamespace

    monkeypatch.setattr(frame_tracker, "_get_active_frame_dir", lambda: tmp_path)
    before = tmp_path / "before.png"
    after = tmp_path / "after.png"
    Image.new("RGB", (800, 600), "black").save(before)
    frame_tracker.save_frame_metadata(before, frame())
    old = frame_tracker.load_frame_metadata(before)
    assert old is not None
    frame_tracker.record_active_frame(old)
    monkeypatch.setattr(computer_use, "_window_info", lambda _: target())

    def capture(hwnd, path, **kwargs):
        Image.new("RGB", (800, 600), "white").save(path)
        return True

    monkeypatch.setattr(computer_use, "capture_window_isolated", capture)
    computer_use._execute_with_after_screenshot(
        SimpleNamespace(after_screenshot=str(after)), target(), lambda: None)
    current = frame_tracker.get_active_frame(17)
    assert current is not None
    assert current.frame_id != old.frame_id, "Next action must not inherit the pre-action frame"
    assert Path(current.image_path).resolve() == after.resolve()


def test_failure_capture_never_captures_a_reused_window(monkeypatch, tmp_path):
    import computer_use
    from types import SimpleNamespace

    replacement = target()
    replacement["pid"] = 84
    monkeypatch.setattr(computer_use, "_window_info", lambda _: replacement)
    captures = []
    monkeypatch.setattr(computer_use, "capture_window_isolated", lambda *a, **k: captures.append(a))

    def fail_action():
        raise RuntimeError("original action error")

    with pytest.raises(RuntimeError, match="original action error"):
        computer_use._execute_with_after_screenshot(
            SimpleNamespace(after_screenshot=str(tmp_path / "failure.png")), target(), fail_action)
    assert captures == [], "Diagnostic capture must remain bound to the original process identity"


def test_cli_frame_gate_rejects_incomplete_identity(monkeypatch):
    import computer_use
    from types import SimpleNamespace

    monkeypatch.setattr(frame_tracker, "get_active_frame", lambda _: None)
    with pytest.raises((ValueError, RuntimeError)):
        computer_use._validate_and_bind_frame(SimpleNamespace(frame=None), {"hwnd": 17, "size": [800, 600]})


def test_cli_metadata_failure_is_not_silent_success(monkeypatch, tmp_path):
    import computer_use
    from types import SimpleNamespace

    monkeypatch.setattr(computer_use, "_window_info", lambda _: target())

    def capture(hwnd, path, **kwargs):
        Image.new("RGB", (800, 600)).save(path)
        return True

    def fail_metadata(*args, **kwargs):
        raise OSError("metadata disk failure")

    monkeypatch.setattr(computer_use, "capture_window_isolated", capture)
    monkeypatch.setattr(frame_tracker, "save_frame_metadata", fail_metadata)
    with pytest.raises(OSError, match="metadata disk failure"):
        computer_use._execute_with_after_screenshot(
            SimpleNamespace(after_screenshot=str(tmp_path / "after.png")), target(), lambda: None)


def test_action_consumes_implicit_frame_even_without_after_capture(monkeypatch):
    import computer_use
    from types import SimpleNamespace

    invalidated = []
    monkeypatch.setattr(frame_tracker, "clear_active_frame", lambda hwnd: invalidated.append(hwnd))
    computer_use._execute_with_after_screenshot(
        SimpleNamespace(after_screenshot=None), target(), lambda: None)
    assert invalidated == [17], "Input can change UI layout even when window bounds stay identical"
