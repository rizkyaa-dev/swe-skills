"""Win32 capture contracts tested with fake device contexts, without UI control."""

import ctypes
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Win32 capture implementation")
if sys.platform == "win32":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import windows_backend as cu


def test_screenshot_timeout_preserves_existing_output_and_removes_temporary_file(tmp_path, monkeypatch):
    destination = tmp_path / "screen.png"
    destination.write_bytes(b"previous screenshot")
    monkeypatch.setattr(cu, "ensure_desktop", lambda: None)
    monkeypatch.setattr(cu, "_require_usable", lambda _: None)

    def timeout(command, **kwargs):
        Path(command[-1]).write_bytes(b"partial")
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(cu.subprocess, "run", timeout)
    with pytest.raises(RuntimeError, match="timed out"):
        cu.capture_window_isolated(123, destination, timeout=0.1)
    assert destination.read_bytes() == b"previous screenshot"
    assert list(tmp_path.iterdir()) == [destination]


def test_getdibits_reads_a_deselected_bitmap_and_releases_resources(tmp_path, monkeypatch):
    state = {"selected": 11, "deleted": [], "released": False}

    def raw_rect(hwnd, pointer):
        rect = pointer._obj
        rect.left = rect.top = 0
        rect.right = rect.bottom = 2
        return True

    def select(dc, bitmap):
        previous = state["selected"]
        state["selected"] = bitmap
        return previous

    def read_bitmap(dc, bitmap, start, rows, buffer, info, mode):
        assert state["selected"] != bitmap, "GetDIBits forbids a bitmap selected into a DC"
        ctypes.memset(buffer, 255, 16)
        return rows

    monkeypatch.setattr(cu, "ensure_desktop", lambda: None)
    monkeypatch.setattr(cu, "_require_usable", lambda _: None)
    monkeypatch.setattr(cu, "get_window_rect", lambda _: (0, 0, 2, 2))
    monkeypatch.setattr(cu, "u32", SimpleNamespace(GetWindowRect=raw_rect, GetWindowDC=lambda _: 1,
                                                 PrintWindow=lambda *args: True,
                                                 ReleaseDC=lambda *args: state.update(released=True)))
    monkeypatch.setattr(cu, "g32", SimpleNamespace(CreateCompatibleDC=lambda _: 2,
                                                 CreateCompatibleBitmap=lambda *args: 22,
                                                 SelectObject=select, GetDIBits=read_bitmap,
                                                 DeleteDC=lambda dc: state["deleted"].append(dc),
                                                 DeleteObject=lambda obj: state["deleted"].append(obj)))
    destination = tmp_path / "captured.png"
    assert cu._capture_window_direct(123, destination)
    assert state["released"] and set(state["deleted"]) == {2, 22}
    with cu.Image.open(destination) as image:
        assert image.size == (2, 2) and image.getpixel((0, 0)) == (255, 255, 255)
