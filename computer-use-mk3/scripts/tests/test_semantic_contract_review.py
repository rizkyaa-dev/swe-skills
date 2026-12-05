"""Semantic discovery must preserve the same observation and coordinate contract."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import frame_tracker
import uia_adapter


def observed(tmp_path):
    image = tmp_path / "frame.png"
    Image.new("RGB", (800, 600)).save(image)
    meta = frame_tracker.FrameMetadata(
        frame_id="semantic-observation", hwnd=17, pid=42,
        exe_path=r"C:\Apps\browser.exe", create_time=1234.5,
        rect=(100, 200, 900, 800), size=(800, 600), timestamp=1235.0,
    )
    frame_tracker.save_frame_metadata(image, meta)
    info = dict(hwnd=17, pid=42, exe_path=r"C:\Apps\browser.exe",
                create_time=1234.5, rect=[100, 200, 900, 800], size=[800, 600])
    return image, info


def test_explicit_frame_and_physical_bounds_keep_their_origin(monkeypatch, tmp_path):
    image, info = observed(tmp_path)
    monkeypatch.setattr(uia_adapter, "find_window", lambda **kwargs: info)
    provider = {"total_found": 1, "candidates": [dict(
        name="Search", control_type="Button", bounds=[300, 400, 40, 40],
        is_offscreen=False, is_enabled=True, runtime_id="1,2,3") ]}
    monkeypatch.setattr(uia_adapter.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout=json.dumps(provider), stderr=""))
    result = uia_adapter.query_semantic_targets(17, frame_path=str(image), name="Search")
    assert result["frame_id"] == "semantic-observation"
    assert result["candidates"][0]["box"] == [200, 200, 240, 240]
    assert result["candidates"][0]["name"] == "Search"


def test_changed_frame_is_rejected_before_uia_provider(monkeypatch, tmp_path):
    image, info = observed(tmp_path)
    Image.new("RGB", (800, 600), "white").save(image)
    monkeypatch.setattr(uia_adapter, "find_window", lambda **kwargs: info)
    monkeypatch.setattr(uia_adapter.subprocess, "run", lambda *a, **kw: pytest.fail(
        "UIA provider called before validating the supplied observation"))
    with pytest.raises((ValueError, RuntimeError)):
        uia_adapter.query_semantic_targets(17, frame_path=str(image))


@pytest.mark.parametrize("change", [
    {"box": [350, 200, 390, 240]}, {"runtime_id": "different"},
    {"name": "Videos"}, {"is_enabled": False}, {"is_offscreen": True},
])
def test_live_semantic_change_is_rejected_without_window_movement(monkeypatch, tmp_path, change):
    image, info = observed(tmp_path)
    meta = frame_tracker.load_frame_metadata(image)
    original = dict(name="Search", control_type="Button", box=[200, 200, 240, 240],
                    runtime_id="42.1.2", is_enabled=True, is_offscreen=False)
    live = {**original, **change}
    monkeypatch.setattr(uia_adapter, "find_window", lambda **kwargs: info)
    monkeypatch.setattr(uia_adapter, "get_active_frame", lambda _: meta)
    monkeypatch.setattr(uia_adapter, "get_cached_candidate", lambda *a: SimpleNamespace(**original))
    monkeypatch.setattr(uia_adapter, "_TARGET_CACHE", {17: {"window_rect": info["rect"]}})
    monkeypatch.setattr(uia_adapter, "query_semantic_targets", lambda *a, **k: {"candidates": [live]})
    with pytest.raises(RuntimeError):
        uia_adapter.resolve_candidate_or_raise(17, "candidate", recheck_live=True)
