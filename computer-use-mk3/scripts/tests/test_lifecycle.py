"""Failure injection verifies cleanup and diagnostics without capturing a real window."""

import io
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import computer_use
import recording
import windows_backend


@pytest.mark.parametrize("fault", ["stopping_write", "capture_stop", "encoder_finish", "event", "final_write"])
def test_finalization_attempts_every_cleanup_and_retains_original_error(tmp_path, monkeypatch, capsys, fault):
    calls = []
    snapshots = []
    state = {"fps": 24, "partial_file": str(tmp_path / "partial.webm"),
             "output": str(tmp_path / "final.webm")}

    def operation(name):
        calls.append(name)
        if name == fault:
            raise OSError(f"injected {fault}")

    def write(path, data):
        operation("stopping_write" if data["status"] == "stopping" else "final_write")
        snapshots.append(dict(data))

    monkeypatch.setattr(recording, "write_json", write)
    monkeypatch.setattr(recording, "append_event", lambda *args, **kwargs: operation("event"))
    capture = SimpleNamespace(received=5, stop=lambda: operation("capture_stop"))
    encoder = SimpleNamespace(written=4, max_queue_depth=2, finish=lambda: operation("encoder_finish"))
    recording._finalize_recording(tmp_path / "state.json", state, capture, encoder,
                                  recording._SamplingStats(unique_frames=3, duplicate_frames=1),
                                  "error", "Original capture failure")
    assert calls == ["stopping_write", "capture_stop", "encoder_finish", "event", "final_write"]
    assert state["status"] == "failed"
    assert "Original capture failure" in state["error"] and f"injected {fault}" in state["error"]
    assert state["encoded_frames"] == 4 and state["duplicated_frames"] == 1
    assert not Path(state["output"]).exists()
    assert f"injected {fault}" in capsys.readouterr().err
    if fault != "final_write":
        assert snapshots[-1]["status"] == "failed"


def test_successful_finalization_publishes_only_after_resources_close(tmp_path, monkeypatch):
    partial = tmp_path / "partial.webm"
    output = tmp_path / "final.webm"
    partial.write_bytes(b"encoded video")
    calls = []
    state = {"fps": 24, "partial_file": str(partial), "output": str(output)}
    monkeypatch.setattr(recording, "write_json", lambda *args: None)
    monkeypatch.setattr(recording, "append_event", lambda *args, **kwargs: calls.append("event"))

    def cleanup(name):
        assert not output.exists() and partial.exists()
        calls.append(name)

    capture = SimpleNamespace(received=1, stop=lambda: cleanup("capture"))
    encoder = SimpleNamespace(written=1, max_queue_depth=1, finish=lambda: cleanup("encoder"))
    recording._finalize_recording(tmp_path / "state.json", state, capture, encoder,
                                  recording._SamplingStats(unique_frames=1), "requested", None)
    assert calls == ["capture", "encoder", "event"]
    assert state["status"] == "completed" and state["file_bytes"] == output.stat().st_size
    assert not partial.exists()


@pytest.mark.parametrize("fault", ["ready_event", "recording_status"])
def test_worker_closes_acquired_resources_when_readiness_persistence_fails(tmp_path, monkeypatch, fault):
    calls = []
    state = {"fps": 24, "target": {"hwnd": 123, "pid": 9},
             "partial_file": str(tmp_path / "partial.webm"), "output": str(tmp_path / "final.webm")}
    capture = SimpleNamespace(start=lambda: calls.append("start"), stop=lambda: calls.append("stop"),
                              first_frame=SimpleNamespace(wait=lambda timeout: True), error=None, received=1,
                              snapshot=lambda: (1, np.zeros((2, 2, 4), dtype=np.uint8), 0))
    encoder = SimpleNamespace(send=lambda _: calls.append("send"), finish=lambda: calls.append("finish"),
                              first_write=SimpleNamespace(wait=lambda timeout: True), error=None,
                              process=SimpleNamespace(pid=10), written=1, max_queue_depth=1)
    monkeypatch.setattr(recording, "read_session", lambda _: state)
    monkeypatch.setattr(recording, "process_in_job", lambda: False)
    monkeypatch.setattr(recording, "WindowCaptureSource", lambda *args: capture)
    monkeypatch.setattr(recording, "VP9Encoder", lambda *args: encoder)
    monkeypatch.setattr(windows_backend, "ensure_desktop", lambda: None)
    monkeypatch.setattr(windows_backend, "_require_usable", lambda _: None)
    monkeypatch.setattr(windows_backend, "u32", SimpleNamespace(
        GetWindowThreadProcessId=lambda hwnd, pointer: setattr(pointer._obj, "value", 9)))

    def write(path, data):
        if fault == "recording_status" and data.get("status") == "recording":
            raise OSError("Readiness status unavailable")

    def event(state, name, **kwargs):
        if fault == "ready_event" and name == "ready":
            raise OSError("Readiness event unavailable")

    monkeypatch.setattr(recording, "write_json", write)
    monkeypatch.setattr(recording, "append_event", event)
    assert recording.run_worker(str(tmp_path / "session.json")) == 1
    assert calls == ["start", "send", "stop", "finish"]
    assert state["status"] == "failed" and "Readiness" in state["error"]
    assert state["stop_reason"] == "error" and not Path(state["output"]).exists()


def test_cli_log_failure_preserves_action_error_and_stops_owned_session(monkeypatch):
    class Stream(io.StringIO):
        def reconfigure(self, **kwargs):
            pass

    stderr = Stream()
    monkeypatch.setattr(computer_use.sys, "stdout", Stream())
    monkeypatch.setattr(computer_use.sys, "stderr", stderr)
    session = {"status": "recording", "session_file": "owned-session"}
    cleanup = []
    monkeypatch.setattr(computer_use, "_resolve", lambda _: {"hwnd": 123})
    monkeypatch.setattr(computer_use, "_require_usable", lambda _: None)
    monkeypatch.setattr(recording, "start_session", lambda *args, **kwargs: session)
    monkeypatch.setattr(recording, "stop_session", lambda path: cleanup.append(path) or
                        {"status": "completed", "stop_reason": "requested"})

    def action(_):
        raise RuntimeError("Original action failure")

    def log(state, event, **kwargs):
        if event == "action_failed":
            raise OSError("Event log unavailable")

    monkeypatch.setattr(computer_use, "_dispatch", action)
    monkeypatch.setattr(recording, "append_event", log)
    assert computer_use.main(["--video-out", "owned.webm", "--video-tail", "0", "activate", "--hwnd", "123"]) == 1
    assert cleanup == ["owned-session"]
    assert "Original action failure" in stderr.getvalue() and "Event log unavailable" in stderr.getvalue()


@pytest.fixture
def startup_worker(monkeypatch):
    class CaptureDependency:
        def __init__(self, window_hwnd=None):
            pass

    child = SimpleNamespace(alive=True, kills=0)

    def kill_child():
        child.alive = False
        child.kills += 1

    child.is_running = lambda: child.alive
    child.kill = kill_child
    child.wait = lambda timeout: 0

    class Worker:
        pid = 424242
        alive = True
        cooperative = True
        killed = False

        def poll(self):
            return None if self.alive else 0

        def wait(self, timeout):
            if self.alive and not self.cooperative:
                raise recording.subprocess.TimeoutExpired("worker", timeout)
            self.alive = False
            child.alive = False
            return 0

        def kill(self):
            self.killed = True
            self.alive = False

    worker = Worker()
    monkeypatch.setitem(sys.modules, "windows_capture", SimpleNamespace(WindowsCapture=CaptureDependency))
    monkeypatch.setattr(recording, "process_in_job", lambda: False)
    monkeypatch.setattr(recording, "resolve_ffmpeg", lambda _: "ffmpeg.exe")
    monkeypatch.setattr(recording.subprocess, "Popen", lambda *args, **kwargs: worker)
    monkeypatch.setattr(recording.psutil, "Process", lambda pid: SimpleNamespace(children=lambda recursive: [child]))
    return worker, child


@pytest.mark.parametrize("failure", [PermissionError("Manifest locked"), ValueError("Invalid manifest"), KeyboardInterrupt()])
def test_every_post_spawn_startup_error_stops_worker(tmp_path, monkeypatch, startup_worker, failure):
    worker, child = startup_worker

    def read(_):
        raise failure

    monkeypatch.setattr(recording, "read_session", read)
    expected = KeyboardInterrupt if isinstance(failure, KeyboardInterrupt) else RuntimeError
    with pytest.raises(expected) as error:
        recording.start_session({"hwnd": 1}, str(tmp_path / "test.webm"), detached=False)
    assert not worker.alive and not child.alive
    assert (tmp_path / "test.stop.json").exists()
    if expected is RuntimeError:
        assert error.value.__cause__ is failure


def test_startup_cleanup_kills_stubborn_worker_even_when_stop_write_fails(tmp_path, monkeypatch, startup_worker):
    worker, child = startup_worker
    worker.cooperative = False
    write = recording.write_json

    def fail_stop(path, state):
        if path.suffixes[-2:] == [".stop", ".json"]:
            raise OSError("Stop request unavailable")
        write(path, state)

    monkeypatch.setattr(recording, "write_json", fail_stop)
    monkeypatch.setattr(recording, "read_session", lambda _: (_ for _ in ()).throw(ValueError("Original startup error")))
    with pytest.raises(RuntimeError) as error:
        recording.start_session({"hwnd": 1}, str(tmp_path / "test.webm"), detached=False)
    assert worker.killed and child.kills == 1
    assert "Original startup error" in str(error.value)
    assert "Stop request unavailable" in str(error.value)


def test_startup_timeout_stops_and_marks_failed(tmp_path, monkeypatch, startup_worker):
    worker, _ = startup_worker
    with pytest.raises(RuntimeError, match="not ready"):
        recording.start_session({"hwnd": 1}, str(tmp_path / "test.webm"), ready_timeout=0.01, detached=False)
    assert not worker.alive
    state = recording.read_session(tmp_path / "test.recording.json")
    assert state["status"] == "failed" and state["stop_reason"] == "startup_timeout"
