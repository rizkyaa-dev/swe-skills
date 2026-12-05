"""Unit tests for UI Automation semantic targeting adapter in computer-use-mk3."""

import pytest
from unittest.mock import patch, MagicMock
from pathlib import Path

import uia_adapter
from uia_adapter import TargetCandidate, query_semantic_targets, resolve_candidate_or_raise
import frame_tracker


@pytest.fixture(autouse=True)
def clean_cache():
    uia_adapter.clear_target_cache()
    frame_tracker.clear_active_frame()
    yield
    uia_adapter.clear_target_cache()
    frame_tracker.clear_active_frame()


def test_coordinate_mapping_accuracy():
    """Verify screen-absolute coordinates map accurately to window-relative box and center."""
    mock_win = {
        "hwnd": 12345,
        "pid": 555,
        "rect": [100, 200, 1100, 800],
        "size": [1000, 600],
        "proc": "test.exe",
    }
    
    mock_ps_output = {
        "total_found": 1,
        "returned": 1,
        "candidates": [
            {
                "name": "Search",
                "control_type": "Button",
                "is_offscreen": False,
                "is_enabled": True,
                "bounds": [250, 300, 80, 40],  # screen X=250, Y=300, W=80, H=40
                "automation_id": "search-btn",
                "runtime_id": "42.1",
                "parent_name": "Channel Tabs",
                "parent_type": "Group",
            }
        ]
    }

    with patch("uia_adapter.find_window", return_value=mock_win), \
         patch("uia_adapter.get_active_frame", return_value=None), \
         patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout=str(mock_ps_output).replace("'", '"').replace("False", "false").replace("True", "true"), stderr="")
        
        res = query_semantic_targets(12345, name="Search")
        assert res["returned"] == 1
        cand = res["candidates"][0]
        
        # Win-relative box: left = 250 - 100 = 150, top = 300 - 200 = 100
        # right = 150 + 80 = 230, bottom = 100 + 40 = 140
        assert cand["box"] == [150, 100, 230, 140]
        # Center = (150 + 40, 100 + 20) = (190, 120)
        assert cand["center"] == [190, 120]
        assert cand["parent_name"] == "Channel Tabs"


def test_ambiguity_disambiguation_multiple_candidates():
    """Verify that multiple targets with the same name are all exposed with distinct contexts."""
    mock_win = {
        "hwnd": 12345,
        "pid": 555,
        "rect": [0, 0, 1920, 1080],
        "size": [1920, 1080],
        "proc": "test.exe",
        "exe_path": "C:\\app.exe",
        "create_time": 1.0,
    }
    
    mock_ps_output = {
        "total_found": 3,
        "returned": 3,
        "candidates": [
            {
                "name": "Search",
                "control_type": "ComboBox",
                "is_offscreen": False,
                "is_enabled": True,
                "bounds": [600, 100, 500, 30],
                "parent_name": "Global Header",
                "parent_type": "Group",
            },
            {
                "name": "Search",
                "control_type": "Button",
                "is_offscreen": False,
                "is_enabled": True,
                "bounds": [1150, 95, 60, 40],
                "parent_name": "Global Header",
                "parent_type": "Group",
            },
            {
                "name": "Search",
                "control_type": "Button",
                "is_offscreen": False,
                "is_enabled": True,
                "bounds": [1040, 560, 40, 40],
                "parent_name": "Channel Tab Bar",
                "parent_type": "Group",
            },
        ]
    }

    with patch("uia_adapter.find_window", return_value=mock_win), \
         patch("uia_adapter.get_active_frame", return_value=None), \
         patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout=str(mock_ps_output).replace("'", '"').replace("False", "false").replace("True", "true"), stderr="")
        
        res = query_semantic_targets(12345, name="Search")
        assert res["returned"] == 3
        cands = res["candidates"]
        
        # All three targets get distinct IDs
        assert [c["id"] for c in cands] == ["target-1", "target-2", "target-3"]
        
        # Channel search is target-3, disambiguated by parent_name and box
        channel_target = next(c for c in cands if c["parent_name"] == "Channel Tab Bar")
        assert channel_target["id"] == "target-3"
        assert channel_target["box"] == [1040, 560, 1080, 600]


def test_stale_target_rejected_on_geometry_change(tmp_path):
    """Verify resolve_candidate_or_raise rejects target if window was resized/moved since discovery."""
    mock_win_initial = {
        "hwnd": 12345,
        "pid": 555,
        "rect": [0, 0, 1920, 1080],
        "size": [1920, 1080],
        "proc": "test.exe",
        "exe_path": "C:\\app.exe",
        "create_time": 1.0,
    }
    
    mock_ps_output = {
        "total_found": 1,
        "returned": 1,
        "candidates": [
            {
                "name": "Play",
                "control_type": "Button",
                "is_offscreen": False,
                "is_enabled": True,
                "bounds": [500, 500, 50, 50],
                "parent_name": "",
                "parent_type": "",
            }
        ]
    }

    # Set active mock frame backed by a real file and matching SHA-256 hash
    shot = tmp_path / "test.png"
    shot.write_bytes(b"fixture-image-bytes")
    meta = frame_tracker.bind_frame_image(
        shot,
        frame_tracker.FrameMetadata(
            hwnd=12345, pid=555, exe_path="C:\\app.exe", create_time=1.0,
            rect=(0, 0, 1920, 1080), size=(1920, 1080), timestamp=1.0,
            frame_id="fid123",
        ),
    )
    frame_tracker.record_active_frame(meta)

    with patch("uia_adapter.find_window", return_value=mock_win_initial), \
         patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0, stdout=str(mock_ps_output).replace("'", '"').replace("False", "false").replace("True", "true"), stderr="")
        
        res = query_semantic_targets(12345, name="Play")
        assert res["returned"] == 1
        tid = res["candidates"][0]["id"]

    # Now simulate window being resized
    mock_win_resized = {
        "hwnd": 12345,
        "pid": 555,
        "rect": [50, 50, 1330, 850],  # 1280x800 resized
        "size": [1280, 800],
        "proc": "test.exe",
        "exe_path": "C:\\app.exe",
        "create_time": 1.0,
    }

    with patch("uia_adapter.find_window", return_value=mock_win_resized), \
         patch("frame_tracker.get_active_frame", return_value=meta):
        with pytest.raises(RuntimeError, match="(Window geometry changed|Window position/rect changed)"):
            resolve_candidate_or_raise(12345, tid)


def test_reject_unknown_target_id(tmp_path):
    """Verify resolve_candidate_or_raise rejects unknown target ID."""
    mock_win = {
        "hwnd": 12345,
        "pid": 555,
        "rect": [0, 0, 1920, 1080],
        "size": [1920, 1080],
        "proc": "test.exe",
        "exe_path": "C:\\app.exe",
        "create_time": 1.0,
    }
    shot = tmp_path / "test.png"
    shot.write_bytes(b"fixture-image-bytes")
    meta = frame_tracker.bind_frame_image(
        shot,
        frame_tracker.FrameMetadata(
            hwnd=12345, pid=555, exe_path="C:\\app.exe", create_time=1.0,
            rect=(0, 0, 1920, 1080), size=(1920, 1080), timestamp=1.0,
            frame_id="fid123",
        ),
    )
    frame_tracker.record_active_frame(meta)

    with patch("uia_adapter.find_window", return_value=mock_win):
        with pytest.raises(ValueError, match="not found in active target cache"):
            resolve_candidate_or_raise(12345, "target-999")


def test_frame_integrity_gate_enforced():
    """Verify resolve_candidate_or_raise requires active frame observation."""
    mock_win = {
        "hwnd": 12345,
        "pid": 555,
        "rect": [0, 0, 1920, 1080],
        "size": [1920, 1080],
        "proc": "test.exe",
        "exe_path": "C:\\app.exe",
        "create_time": 1.0,
    }
    # No active frame recorded
    with patch("uia_adapter.find_window", return_value=mock_win), \
         patch("uia_adapter.get_active_frame", return_value=None):
        with pytest.raises(RuntimeError, match="No active frame observation found"):
            resolve_candidate_or_raise(12345, "target-1")
