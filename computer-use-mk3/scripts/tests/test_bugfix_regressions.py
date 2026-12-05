"""Permanent regression tests for verified defects across computer-use-mk3 scripts."""

from __future__ import annotations

import io
import json
import os
import queue
import sys
import threading
import unittest.mock as mock
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import annotate_screenshot
import app_discovery
import app_launcher
import computer_use
import frame_tracker
import input_actions
import recording
import target_session
import uia_adapter
import windows_backend
import workflow


# ---------------------------------------------------------------------------
# BUG-01: TargetSession.scroll(at=...) must not double-offset window origin
# ---------------------------------------------------------------------------
def test_bug01_target_session_scroll_does_not_double_offset(tmp_path, monkeypatch):
    win = {
        "hwnd": 123, "pid": 456, "exe_path": r"C:\fixture.exe",
        "create_time": 1000.0, "rect": [400, 300, 1000, 700], "size": [600, 400],
    }
    moved = []
    monkeypatch.setattr(target_session.backend, "_window_info", lambda _: dict(win))
    monkeypatch.setattr(target_session.backend, "assert_window_identity", lambda *a, **k: None)
    monkeypatch.setattr(target_session.backend, "_assert_foreground", lambda _: None)
    monkeypatch.setattr(target_session.backend, "get_window_rect", lambda _: (400, 300, 1000, 700))
    monkeypatch.setattr(
        target_session.backend, "capture_window_isolated",
        lambda h, p, timeout=5.0: (Image.new("RGB", (600, 400), "black").save(p) or True),
    )
    monkeypatch.setattr(frame_tracker, "_get_active_frame_dir", lambda: tmp_path)
    monkeypatch.setattr(input_actions, "ensure_desktop", lambda: None)
    monkeypatch.setattr(input_actions, "_require_usable", lambda _: None)
    monkeypatch.setattr(input_actions, "get_window_rect", lambda _: (400, 300, 1000, 700))
    monkeypatch.setattr(input_actions, "_assert_point_on", lambda *a: None)
    monkeypatch.setattr(input_actions, "_move_cursor", lambda x, y: moved.append((x, y)))
    monkeypatch.setattr(input_actions, "_send_inputs", lambda *a: None)
    monkeypatch.setattr(input_actions.time, "sleep", lambda _: None)

    sess = target_session.TargetSession(dict(win))
    sess.calibrate(tmp_path / "base.png")
    sess.scroll(steps=1, at=(250, 200))
    assert moved == [(650, 500), (650, 500)]


# ---------------------------------------------------------------------------
# BUG-02: frame_tracker.clear_active_frame(None) must actually remove disk files
# ---------------------------------------------------------------------------
def test_bug02_clear_active_frame_all_removes_persisted_files(tmp_path, monkeypatch):
    monkeypatch.setattr(frame_tracker, "_get_active_frame_dir", lambda: tmp_path)
    meta = frame_tracker.FrameMetadata(
        frame_id="f1", hwnd=999, pid=10, exe_path=r"C:\app.exe",
        create_time=100.0, rect=(0, 0, 800, 600), size=(800, 600), timestamp=101.0,
    )
    frame_tracker.record_active_frame(meta)
    assert (tmp_path / "hwnd_999.json").exists()
    frame_tracker.clear_active_frame(None)
    assert list(tmp_path.glob("*.json")) == []


# ---------------------------------------------------------------------------
# BUG-03: Active frames retain SHA-256 image_hash and reject tampered/deleted files
# ---------------------------------------------------------------------------
def test_bug03_implicit_active_frame_detects_tampered_and_deleted_image(tmp_path, monkeypatch):
    shot = tmp_path / "shot.png"
    target = {
        "hwnd": 77, "pid": 88, "exe_path": r"C:\app.exe", "create_time": 200.0,
        "rect": [0, 0, 800, 600], "size": [800, 600], "title": "App",
    }
    monkeypatch.setattr(frame_tracker, "_get_active_frame_dir", lambda: tmp_path)
    monkeypatch.setattr(computer_use, "_resolve", lambda _: dict(target))
    monkeypatch.setattr(
        computer_use, "capture_window_isolated",
        lambda h, out, timeout=5.0: (Image.new("RGB", (800, 600), "black").save(out) or True),
    )

    args = computer_use._build_parser().parse_args(["screenshot", "--hwnd", "77", "--out", str(shot)])
    with redirect_stdout(io.StringIO()):
        computer_use._dispatch(args)

    active = frame_tracker.get_active_frame(77)
    assert active is not None and active.image_hash is not None

    # Tampered image bytes must be rejected on implicit active-frame validation
    Image.new("RGB", (800, 600), "white").save(shot)
    with pytest.raises(RuntimeError, match="do not match"):
        computer_use._validate_and_bind_frame(SimpleNamespace(frame=None), target)

    # Deleted image must also be rejected when image_hash was recorded
    shot.unlink()
    with pytest.raises(RuntimeError, match="missing|unreadable"):
        frame_tracker.validate_frame_alignment(target, active)


def test_bug03_target_session_calibrate_records_image_hash(tmp_path, monkeypatch):
    win = {
        "hwnd": 78, "pid": 89, "exe_path": r"C:\app.exe", "create_time": 200.0,
        "rect": [0, 0, 400, 300], "size": [400, 300],
    }
    monkeypatch.setattr(frame_tracker, "_get_active_frame_dir", lambda: tmp_path)
    monkeypatch.setattr(target_session.backend, "_window_info", lambda _: dict(win))
    monkeypatch.setattr(target_session.backend, "assert_window_identity", lambda *a, **k: None)
    monkeypatch.setattr(
        target_session.backend, "capture_window_isolated",
        lambda h, out, timeout=5.0: (Image.new("RGB", (400, 300), "blue").save(out) or True),
    )
    sess = target_session.TargetSession(dict(win))
    sess.calibrate(tmp_path / "cal.png")
    assert sess.active_frame is not None and sess.active_frame.image_hash is not None
    assert frame_tracker.get_active_frame(78).image_hash == sess.active_frame.image_hash


# ---------------------------------------------------------------------------
# BUG-04: Screenshot of elevated window (AccessDenied -> None identity) must not crash TypeError
# ---------------------------------------------------------------------------
def test_bug04_screenshot_elevated_window_does_not_crash_or_fabricate_identity(tmp_path, monkeypatch, capsys):
    shot = tmp_path / "elevated.png"
    elevated = {
        "hwnd": 500, "pid": 4, "proc": "unknown", "exe_path": None, "create_time": None,
        "identity_errors": ["exe: AccessDenied", "create_time: AccessDenied"],
        "rect": [0, 0, 800, 600], "size": [800, 600], "title": "Task Manager",
    }
    monkeypatch.setattr(computer_use, "ensure_desktop", lambda: "Default")
    monkeypatch.setattr(computer_use, "_resolve", lambda _: dict(elevated))
    monkeypatch.setattr(
        computer_use, "capture_window_isolated",
        lambda h, out, timeout=5.0: (Image.new("RGB", (800, 600), "white").save(out) or True),
    )
    monkeypatch.setattr(frame_tracker, "_get_active_frame_dir", lambda: tmp_path)

    rc = computer_use.main(["screenshot", "--hwnd", "500", "--out", str(shot), "--json"])
    assert rc == 0
    assert shot.exists()
    data = json.loads(capsys.readouterr().out)
    assert data["status"] == "captured"
    assert data["frame_id"] is None
    assert frame_tracker.get_active_frame(500) is None
    assert not shot.with_suffix(".png.meta.json").exists()


# ---------------------------------------------------------------------------
# BUG-05: uia_adapter cache overwrite, disk clear, frame_id check, substring, center, CREATE_NO_WINDOW
# ---------------------------------------------------------------------------
def test_bug05_uia_recheck_preserves_cache_and_enforces_frame_id_and_disk_clear(tmp_path, monkeypatch):
    uia_adapter._TARGET_CACHE.clear()
    shot1, shot2 = tmp_path / "f1.png", tmp_path / "f2.png"
    Image.new("RGB", (800, 600), "black").save(shot1)
    Image.new("RGB", (800, 600), "white").save(shot2)
    win_info = {
        "hwnd": 300, "pid": 40, "exe_path": r"C:\app.exe", "create_time": 10.0,
        "rect": [100, 200, 900, 800], "size": [800, 600],
    }
    m1 = frame_tracker.bind_frame_image(
        shot1, frame_tracker.FrameMetadata("frame-1", 300, 40, r"C:\app.exe", 10.0, (100, 200, 900, 800), (800, 600), 11.0)
    )
    m2 = frame_tracker.bind_frame_image(
        shot2, frame_tracker.FrameMetadata("frame-2", 300, 40, r"C:\app.exe", 10.0, (100, 200, 900, 800), (800, 600), 12.0)
    )
    frame_tracker.save_frame_metadata(shot1, m1)
    frame_tracker.save_frame_metadata(shot2, m2)

    ps_two = json.dumps({
        "total_found": 2, "returned": 2,
        "candidates": [
            {"name": "Save", "control_type": "Button", "is_offscreen": False, "is_enabled": True,
             "bounds": [200, 300, 40, 40], "runtime_id": "1.1"},
            {"name": "Cancel", "control_type": "Button", "is_offscreen": False, "is_enabled": True,
             "bounds": [300, 300, 40, 40], "runtime_id": "1.2"},
        ],
    })
    ps_one = json.dumps({
        "total_found": 1, "returned": 1,
        "candidates": [
            {"name": "Save", "control_type": "Button", "is_offscreen": False, "is_enabled": True,
             "bounds": [200, 300, 40, 40], "runtime_id": "1.1"},
        ],
    })
    monkeypatch.setattr(frame_tracker, "_get_active_frame_dir", lambda: tmp_path)
    monkeypatch.setattr(uia_adapter, "find_window", lambda **kw: dict(win_info))

    seen_cmds = []
    seen_kwargs = []

    def fake_run(cmd, **kw):
        seen_cmds.append(cmd)
        seen_kwargs.append(kw)
        payload = json.loads(kw["input"])
        out = ps_one if payload.get("exact") else ps_two
        return SimpleNamespace(returncode=0, stdout=out, stderr="")

    monkeypatch.setattr(uia_adapter.subprocess, "run", fake_run)

    res = uia_adapter.query_semantic_targets(300, frame_path=str(shot1))
    assert res["returned"] == 2
    assert "-Mta" in seen_cmds[0]
    assert seen_kwargs[0].get("creationflags", 0) == getattr(uia_adapter.subprocess, "CREATE_NO_WINDOW", 0)

    # 05b: recheck_live=True must NOT clobber sibling target-2 in RAM or disk cache
    resolved = uia_adapter.resolve_candidate_or_raise(300, "target-1", frame_path=str(shot1), recheck_live=True)
    assert resolved.name == "Save"
    sibling = uia_adapter.get_cached_candidate(300, "target-2")
    assert sibling is not None and sibling.name == "Cancel"

    # 05d: stale frame_id must be rejected even with identical rect
    with pytest.raises(RuntimeError, match="frame"):
        uia_adapter.resolve_candidate_or_raise(300, "target-1", frame_path=str(shot2), recheck_live=False)

    # 05d: clear_target_cache must remove disk cache too
    uia_adapter.clear_target_cache(300)
    assert uia_adapter.get_cached_candidate(300, "target-1") is None


def test_bug05_cli_targets_uses_literal_substring_and_click_target_matches_center(tmp_path, monkeypatch):
    shot = tmp_path / "f1.png"
    Image.new("RGB", (800, 600), "black").save(shot)
    win_info = {
        "hwnd": 301, "pid": 41, "exe_path": r"C:\app.exe", "create_time": 10.0,
        "rect": [100, 200, 900, 800], "size": [800, 600],
    }
    m1 = frame_tracker.bind_frame_image(
        shot, frame_tracker.FrameMetadata("frame-1", 301, 41, r"C:\app.exe", 10.0, (100, 200, 900, 800), (800, 600), 11.0)
    )
    frame_tracker.save_frame_metadata(shot, m1)
    monkeypatch.setattr(frame_tracker, "_get_active_frame_dir", lambda: tmp_path)
    monkeypatch.setattr(computer_use, "_resolve", lambda _: dict(win_info))
    monkeypatch.setattr(uia_adapter, "find_window", lambda **kw: dict(win_info))

    captured_payload = {}

    def fake_run(cmd, **kw):
        captured_payload.update(json.loads(kw["input"]))
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps({
                "total_found": 2, "returned": 2,
                "candidates": [
                    {"name": "Hidden", "control_type": "Button", "is_offscreen": True, "is_enabled": True,
                     "bounds": [200, 300, 40, 40], "runtime_id": "1.0"},
                    {"name": "Save (Ctrl+S)", "control_type": "Button", "is_offscreen": False, "is_enabled": True,
                     "bounds": [200, 300, 40, 40], "runtime_id": "1.1"},
                ],
            }),
            stderr="",
        )

    monkeypatch.setattr(uia_adapter.subprocess, "run", fake_run)
    args = computer_use._build_parser().parse_args([
        "targets", "--hwnd", "301", "--frame", str(shot), "--query", "Save (Ctrl+S)", "--json",
    ])
    out = io.StringIO()
    with redirect_stdout(out):
        computer_use._dispatch(args)
    parsed = json.loads(out.getvalue())
    # CLI substring query must NOT pass regex pattern; include_offscreen and win_rect must be sent to PS
    assert captured_payload["pattern"] is None
    assert captured_payload["name"] == "Save (Ctrl+S)"
    assert captured_payload["include_offscreen"] is False
    assert captured_payload["win_rect"] == [100, 200, 800, 600]
    # Sequential numbering without gaps after skipping offscreen
    assert parsed["candidates"][0]["id"] == "target-1"

    # click-target must click the exact reported cand.center
    clicked = []
    monkeypatch.setattr(computer_use, "click_coords", lambda x, y, **kw: clicked.append((x, y)) or (x, y))
    monkeypatch.setattr(uia_adapter, "resolve_candidate_or_raise", lambda **kw: uia_adapter.get_cached_candidate(301, "target-1"))
    click_args = computer_use._build_parser().parse_args([
        "click-target", "--hwnd", "301", "--target-id", "target-1", "--frame", str(shot),
    ])
    with redirect_stdout(io.StringIO()):
        computer_use._dispatch(click_args)
    assert clicked == [tuple(parsed["candidates"][0]["center"])]


def test_bug05_uia_ps_script_substring_and_dpi_and_offscreen_filter():
    # Verify the PowerShell script itself uses literal IndexOf for substring, PerMonitorV2 DPI, and filters offscreen before maxResults
    ps = uia_adapter._UIA_DISCOVERY_PS
    assert "IndexOf(" in ps and "OrdinalIgnoreCase" in ps
    assert "SetProcessDpiAwarenessContext" in ps
    assert "include_offscreen" in ps
    with pytest.raises(ValueError, match="max_results"):
        uia_adapter.query_semantic_targets(1, max_results=0)


# ---------------------------------------------------------------------------
# BUG-06: activate_window must not falsely succeed when only an owned popup is foreground
# ---------------------------------------------------------------------------
def test_bug06_activate_window_does_not_accept_owned_popup_by_default(monkeypatch):
    requested = []
    fake_u32 = SimpleNamespace(
        IsWindow=lambda h: h in (100, 200),
        IsIconic=lambda h: False,
        GetAncestor=lambda h, _: h,
        GetWindow=lambda h, _: 100 if h == 200 else 0,
        GetWindowTextLengthW=lambda h: 0,
    )
    monkeypatch.setattr(windows_backend, "ensure_desktop", lambda: "Default")
    monkeypatch.setattr(windows_backend, "u32", fake_u32)
    monkeypatch.setattr(windows_backend, "_foreground", lambda: 200)
    monkeypatch.setattr(windows_backend, "_request_foreground", lambda hwnd, alt: requested.append((hwnd, alt)))
    monkeypatch.setattr(windows_backend, "FOREGROUND_TIMEOUT_S", 0.02)
    monkeypatch.setattr(windows_backend.time, "sleep", lambda _: None)

    with pytest.raises(RuntimeError, match="owned popup/dialog"):
        windows_backend.activate_window(100)
    assert len(requested) == 2  # actually attempted activation before rejecting

    # allow_owned=True remains available for startup dialog attachment in app_launcher
    requested.clear()
    windows_backend.activate_window(100, allow_owned=True)
    assert requested == []


# ---------------------------------------------------------------------------
# BUG-07: hotkey/type must validate frame BEFORE activating and recheck post-activation rect
# ---------------------------------------------------------------------------
def test_bug07_hotkey_validates_frame_before_activation_and_rejects_post_activation_move(tmp_path, monkeypatch):
    activated = []
    state = {"rect": [0, 0, 800, 600], "size": [800, 600]}

    def fake_activate(hwnd, maximize=False):
        activated.append(hwnd)
        state["rect"] = [100, 100, 1124, 868]
        state["size"] = [1024, 768]

    def fake_info(hwnd):
        return {"hwnd": 17, "pid": 42, "exe_path": r"C:\app.exe", "create_time": 10.0, **state}

    monkeypatch.setattr(frame_tracker, "_get_active_frame_dir", lambda: tmp_path)
    monkeypatch.setattr(computer_use, "_resolve", lambda _: fake_info(17))
    monkeypatch.setattr(computer_use, "_window_info", fake_info)
    monkeypatch.setattr(computer_use, "activate_window", fake_activate)
    monkeypatch.setattr(computer_use, "_foreground", lambda: 17)
    monkeypatch.setattr(computer_use, "_describe", lambda _: "HWND 17")
    sent = []
    monkeypatch.setattr(computer_use, "send_hotkey", lambda *a, **k: sent.append(1))

    args = computer_use._build_parser().parse_args(["hotkey", "--hwnd", "17", "--keys", "enter"])
    # Case A: missing frame -> must fail BEFORE activating window
    with pytest.raises(RuntimeError, match="No active observation"):
        computer_use._dispatch(args)
    assert activated == [] and sent == []

    # Case B: active frame matches pre-activation rect, activate moves window -> must reject before send_hotkey
    state["rect"], state["size"] = [0, 0, 800, 600], [800, 600]
    m = frame_tracker.FrameMetadata("f", 17, 42, r"C:\app.exe", 10.0, (0, 0, 800, 600), (800, 600), 11.0)
    frame_tracker.record_active_frame(m)
    with pytest.raises(RuntimeError, match="position/rect changed"):
        computer_use._dispatch(args)
    assert sent == []


# ---------------------------------------------------------------------------
# BUG-08: workflow.wait_until must not deterministically timeout when stable_for < timeout
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("timeout,interval,stable_for", [
    (0.5, 0.3, 0.4),
    (0.55, 0.6, 0.5),
    (0.4, 0.3, 0.35),
])
def test_bug08_wait_until_settles_within_timeout(monkeypatch, timeout, interval, stable_for):
    clk = SimpleNamespace(t=0.0)
    monkeypatch.setattr(
        workflow, "time",
        SimpleNamespace(monotonic=lambda: clk.t, sleep=lambda d: setattr(clk, "t", clk.t + d)),
    )
    workflow.wait_until(lambda: True, timeout=timeout, interval=interval, stable_for=stable_for)
    assert stable_for <= clk.t < timeout


# ---------------------------------------------------------------------------
# BUG-09: app_discovery & app_launcher guards and WMI desktop qualification
# ---------------------------------------------------------------------------
def test_bug09_launch_exe_rejects_relative_path(tmp_path, monkeypatch):
    rel_exe = tmp_path / "fake_rel.exe"
    rel_exe.write_bytes(b"fixture")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(app_launcher.AppLaunchError) as exc:
        app_launcher._select(None, "fake_rel.exe")
    assert exc.value.result["status"] == "unsupported"


def test_bug09_forward_slash_unc_rejected_as_unsupported():
    cand = app_discovery.AppCandidate("App", "//server/share/app.exe", ["test"])
    res = app_discovery.validate_candidate("App", cand, explicit=True)
    assert res.validation == "unsupported" and "Network" in (res.reason or "")


def test_bug09_registry_missing_default_value_does_not_abort_remaining_subkeys(monkeypatch):
    class FakeKey:
        def __init__(self, name):
            self.name = name
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    monkeypatch.setattr(app_discovery.winreg, "OpenKey", lambda hive, sub, *a: FakeKey(sub))
    monkeypatch.setattr(app_discovery.winreg, "QueryInfoKey", lambda k: (2, 0, 0))
    monkeypatch.setattr(app_discovery.winreg, "EnumKey", lambda k, idx: ["laragon.exe", "Laragon.exe"][idx])

    def fake_qval(k, val_name):
        if k.name == "laragon.exe":
            raise FileNotFoundError("no default")
        if val_name == "":
            return (r"C:\laragon\laragon.exe", 1)
        raise FileNotFoundError()

    monkeypatch.setattr(app_discovery.winreg, "QueryValueEx", fake_qval)
    diags = []
    found = list(app_discovery._registry("Laragon", app_discovery._Budget(float("inf")), diags))
    assert len(found) == 4  # 2 hives x 2 views each found the second subkey
    assert diags == []


def test_bug09_version_info_handles_none_translations(monkeypatch):
    monkeypatch.setattr(app_discovery.win32api, "GetFileVersionInfo", lambda *a: None)
    assert app_discovery._version_info(r"C:\fake.exe") == {}


def test_bug09_wmi_qualifies_bare_desktop_name():
    assert app_launcher._qualify_wmi_desktop("Default") == r"WinSta0\Default"
    assert app_launcher._qualify_wmi_desktop(r"WinSta0\Default") == r"WinSta0\Default"


# ---------------------------------------------------------------------------
# BUG-10: CLI ensure_desktop ordering, --video-out+--json, preview offset, after_screenshot honesty
# ---------------------------------------------------------------------------
def test_bug10_apps_find_and_help_do_not_require_interactive_desktop(monkeypatch):
    monkeypatch.setattr(computer_use, "ensure_desktop", lambda: (_ for _ in ()).throw(RuntimeError("locked")))
    with pytest.raises(SystemExit) as exc:
        computer_use.main(["--help"])
    assert exc.value.code == 0

    monkeypatch.setattr(
        computer_use, "find_apps",
        lambda name: {"status": "not_found", "query": name, "candidates": [], "coverage_complete": True, "diagnostics": [], "scanned": 0},
    )
    assert computer_use.main(["apps", "find", "--name", "MissingApp", "--json"]) == 0


def test_bug10_video_out_with_json_emits_single_valid_json_document(tmp_path, monkeypatch, capsys):
    shot = tmp_path / "obs.png"
    Image.new("RGB", (800, 600), "white").save(shot)
    t_info = {"hwnd": 17, "pid": 42, "exe_path": r"C:\app.exe", "create_time": 10.0,
              "rect": [0, 0, 800, 600], "size": [800, 600]}
    m = frame_tracker.bind_frame_image(
        shot, frame_tracker.FrameMetadata("f1", 17, 42, r"C:\app.exe", 10.0, (0, 0, 800, 600), (800, 600), 11.0)
    )
    frame_tracker.save_frame_metadata(shot, m)
    monkeypatch.setattr(computer_use, "ensure_desktop", lambda: "Default")
    monkeypatch.setattr(computer_use, "_resolve", lambda _: dict(t_info))
    monkeypatch.setattr(computer_use, "_require_usable", lambda _: None)
    monkeypatch.setattr(computer_use, "click_coords", lambda *a, **k: (10, 10))
    monkeypatch.setattr(frame_tracker, "_get_active_frame_dir", lambda: tmp_path)
    monkeypatch.setattr(recording, "start_session", lambda *a, **k: {"status": "recording", "session_file": "s.json"})
    monkeypatch.setattr(recording, "append_event", lambda *a, **k: None)
    monkeypatch.setattr(recording, "stop_session", lambda *a, **k: {"status": "completed", "stop_reason": "requested"})

    rc = computer_use.main([
        "--video-out", str(tmp_path / "v.webm"), "--video-tail", "0",
        "click", "--hwnd", "17", "--x", "10", "--y", "10", "--relative",
        "--frame", str(shot), "--json",
    ])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["command"] == "click"
    assert payload["recording"]["status"] == "completed"


def test_bug10_click_preview_without_relative_converts_screen_to_window_coords(tmp_path, monkeypatch):
    shot, prev = tmp_path / "obs.png", tmp_path / "prev.png"
    Image.new("RGB", (400, 300), "white").save(shot)
    t_info = {"hwnd": 17, "pid": 42, "exe_path": r"C:\app.exe", "create_time": 10.0,
              "rect": [500, 400, 900, 700], "size": [400, 300]}
    m = frame_tracker.bind_frame_image(
        shot, frame_tracker.FrameMetadata("f1", 17, 42, r"C:\app.exe", 10.0, (500, 400, 900, 700), (400, 300), 11.0)
    )
    frame_tracker.save_frame_metadata(shot, m)
    marks = []
    monkeypatch.setattr(computer_use, "_resolve", lambda _: dict(t_info))
    monkeypatch.setattr(computer_use, "click_coords", lambda *a, **k: (550, 450))
    monkeypatch.setattr(frame_tracker, "_get_active_frame_dir", lambda: tmp_path)
    monkeypatch.setattr(annotate_screenshot, "annotate_screenshot", lambda *a, **kw: marks.append(kw.get("mark_point")))

    args = computer_use._build_parser().parse_args([
        "click", "--hwnd", "17", "--x", "550", "--y", "450", "--frame", str(shot), "--preview", str(prev),
    ])
    with redirect_stdout(io.StringIO()):
        computer_use._dispatch(args)
    assert marks == [(50, 50)]


def test_bug10_pid_reuse_does_not_report_nonexistent_after_screenshot(tmp_path, monkeypatch, capsys):
    shot, after = tmp_path / "obs.png", tmp_path / "after.png"
    Image.new("RGB", (400, 300), "white").save(shot)
    t_info = {"hwnd": 17, "pid": 42, "exe_path": r"C:\app.exe", "create_time": 10.0,
              "rect": [0, 0, 400, 300], "size": [400, 300]}
    m = frame_tracker.bind_frame_image(
        shot, frame_tracker.FrameMetadata("f1", 17, 42, r"C:\app.exe", 10.0, (0, 0, 400, 300), (400, 300), 11.0)
    )
    frame_tracker.save_frame_metadata(shot, m)
    monkeypatch.setattr(computer_use, "_resolve", lambda _: dict(t_info))
    monkeypatch.setattr(computer_use, "_window_info", lambda _: {**t_info, "pid": 999})
    monkeypatch.setattr(computer_use, "click_coords", lambda *a, **k: (50, 50))
    monkeypatch.setattr(frame_tracker, "_get_active_frame_dir", lambda: tmp_path)

    args = computer_use._build_parser().parse_args([
        "click", "--hwnd", "17", "--x", "50", "--y", "50", "--relative",
        "--frame", str(shot), "--after-screenshot", str(after), "--json",
    ])
    computer_use._dispatch(args)
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["after_screenshot"] is None
    assert not after.exists()


# ---------------------------------------------------------------------------
# BUG-11: recording burst catch-up, stop_file PermissionError retry, zero-size fit_frame
# ---------------------------------------------------------------------------
def test_bug11_sample_frames_realigns_after_stall_without_queue_overflow(tmp_path, monkeypatch):
    stop_path = tmp_path / "stop.json"
    state = {
        "id": "rec1", "fps": 24, "max_duration": 10.0, "source_size": [4, 4],
        "resize_policy": "fit", "target": {"hwnd": 1}, "stop_file": str(stop_path),
    }
    clk = SimpleNamespace(t=0.25)

    def advance_and_stop(d):
        clk.t += d
        recording.write_json(stop_path, {"id": "rec1", "reason": "requested"})

    stats = recording._SamplingStats(started=0.0, unique_frames=1)
    enc = object.__new__(recording.VP9Encoder)
    enc.queue = queue.Queue(maxsize=4)
    enc.process = SimpleNamespace(poll=lambda: None)
    enc.error = None
    enc.written = 1
    enc.max_queue_depth = 0
    cap = SimpleNamespace(
        error=None, closed=threading.Event(), received=1,
        snapshot=lambda: (1, np.zeros((4, 4, 4), dtype=np.uint8), 0),
    )
    monkeypatch.setattr(recording.time, "monotonic", lambda: clk.t)
    monkeypatch.setattr(recording.time, "sleep", advance_and_stop)
    monkeypatch.setattr(windows_backend, "u32", SimpleNamespace(IsWindow=lambda h: True, IsIconic=lambda h: False))

    reason = recording._sample_frames(str(tmp_path / "s.json"), state, cap, enc, 4, 4, 1, b"\x00" * 64, stats)
    assert reason == "requested"
    assert enc.queue.qsize() == 1  # single resynced frame, no burst overflow


def test_bug11_sample_frames_retries_transient_permission_error_on_stop_file(tmp_path, monkeypatch):
    stop_path = tmp_path / "stop.json"
    recording.write_json(stop_path, {"id": "rec1", "reason": "requested"})
    state = {
        "id": "rec1", "fps": 24, "max_duration": 10.0, "source_size": [4, 4],
        "resize_policy": "fit", "target": {"hwnd": 1}, "stop_file": str(stop_path),
    }
    real_read = Path.read_text
    attempts = []

    def flaky_read(self, *a, **kw):
        if self == stop_path:
            attempts.append(1)
            if len(attempts) < 3:
                raise PermissionError("transient lock")
        return real_read(self, *a, **kw)

    monkeypatch.setattr(Path, "read_text", flaky_read)
    monkeypatch.setattr(recording.time, "sleep", lambda _: None)
    stats = recording._SamplingStats(started=0.0, unique_frames=1)
    cap = SimpleNamespace(error=None, closed=threading.Event(), received=1)
    reason = recording._sample_frames(str(tmp_path / "s.json"), state, cap, None, 4, 4, 1, b"", stats)
    assert reason == "requested" and len(attempts) == 3


def test_bug11_fit_frame_rejects_zero_dimensions():
    with pytest.raises(ValueError, match="non-positive"):
        recording.fit_frame(np.zeros((0, 10, 4), dtype=np.uint8), 10, 10)


# ---------------------------------------------------------------------------
# BUG-12: _normalize_coords avoids truncation off-by-1 across standard widths
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("w", [1920, 2560, 3840])
def test_bug12_normalize_coords_has_zero_off_by_one(monkeypatch, w):
    monkeypatch.setattr(
        input_actions, "u32",
        SimpleNamespace(GetSystemMetrics=lambda m: {76: 0, 77: 0, 78: w, 79: 1080}[m]),
    )
    for sx in range(w):
        nx, _ = input_actions._normalize_coords(sx, 0)
        assert (nx * w) // 65536 == sx
