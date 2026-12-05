"""Recording invariants independent of an interactive desktop."""

import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import recording


@pytest.mark.parametrize("kwargs", [
    {"fps": 0}, {"fps": 61}, {"crf": -1}, {"crf": 64},
    {"duration": float("nan")}, {"duration": float("inf")}, {"duration": -1},
    {"ready_timeout": float("nan")}, {"ready_timeout": 0}, {"threads": 0}, {"threads": 17},
    {"resize_policy": "unknown"},
])
def test_invalid_start_never_reserves_output(tmp_path, kwargs):
    with pytest.raises(ValueError):
        recording.start_session({}, str(tmp_path / "test.webm"), **kwargs)
    assert list(tmp_path.iterdir()) == []


def test_atomic_state_and_session_identity(tmp_path):
    path = tmp_path / "session.recording.json"
    state = {"kind": recording.KIND, "schema_version": 1, "session_file": str(path.resolve()), "status": "completed"}
    recording.write_json(path, state)
    assert recording.read_session(path) == state
    assert list(tmp_path.iterdir()) == [path]
    moved = tmp_path / "moved.json"
    moved.write_text(path.read_text())
    with pytest.raises(ValueError, match="moved"):
        recording.read_session(moved)


def test_atomic_publish_retries_windows_sharing_conflict(tmp_path, monkeypatch):
    replace = recording.os.replace
    attempts = []

    def conflicted_replace(source, destination):
        attempts.append(source)
        if len(attempts) < 3:
            raise PermissionError("Reader temporarily denies delete sharing")
        replace(source, destination)

    monkeypatch.setattr(recording.os, "replace", conflicted_replace)
    path = tmp_path / "state.json"
    path.write_text('{"previous": true}')
    recording.write_json(path, {"new": True})
    assert json.loads(path.read_text()) == {"new": True}
    assert len(attempts) == 3 and list(tmp_path.iterdir()) == [path]


def test_pid_reuse_does_not_count_as_our_worker(monkeypatch):
    monkeypatch.setattr(recording.psutil, "Process", lambda _: SimpleNamespace(create_time=lambda: 222, is_running=lambda: True))
    assert not recording.worker_alive({"worker_pid": 123, "worker_created_at": 111})


def test_stop_is_idempotent_for_completed_session(tmp_path):
    path = tmp_path / "state.json"
    recording.write_json(path, {"kind": recording.KIND, "schema_version": 1, "session_file": str(path.resolve()), "status": "completed"})
    assert recording.stop_session(str(path))["status"] == "completed"
    assert list(tmp_path.iterdir()) == [path]


def test_fit_keeps_native_pixels_without_upscaling():
    source = np.full((3, 5, 4), 77, dtype=np.uint8)
    fitted = recording.fit_frame(source, 8, 8)
    assert fitted.shape == (8, 8, 4)
    assert np.count_nonzero(np.all(fitted == 77, axis=2)) == 15
    assert np.array_equal(fitted[2:5, 1:6], source)


def test_fit_larger_frame_keeps_whole_content():
    source = np.zeros((8, 12, 4), dtype=np.uint8)
    source[:, :6] = [0, 0, 255, 255]
    source[:, 6:] = [0, 255, 0, 255]
    fitted = recording.fit_frame(source, 6, 4)
    assert np.array_equal(fitted[1, 1], [0, 0, 255, 255])
    assert np.array_equal(fitted[1, 4], [0, 255, 0, 255])


def test_capture_callback_owns_pixels_after_native_view_changes():
    source = object.__new__(recording.WindowCaptureSource)
    source.lock = threading.Lock()
    source.first_frame = threading.Event()
    source.closed = threading.Event()
    source.received = 0
    source.latest = None
    source.error = None
    native_view = np.full((2, 2, 4), 32, dtype=np.uint8)
    source.on_frame(SimpleNamespace(frame_buffer=native_view, timespan=100), None)
    native_view[:] = 0
    version, owned, timestamp = source.snapshot()
    assert version == 1 and timestamp == 100
    assert np.all(owned == 32)


def test_encoder_backpressure_is_explicit():
    encoder = object.__new__(recording.VP9Encoder)
    encoder.queue = recording.queue.Queue(maxsize=1)
    encoder.process = SimpleNamespace(poll=lambda: None)
    encoder.error = None
    encoder.max_queue_depth = 0
    encoder.send(b"first")
    with pytest.raises(RuntimeError, match="cannot keep up"):
        encoder.send(b"second")


def test_writer_retries_short_pipe_writes():
    written = bytearray()

    def write(view):
        count = min(2, len(view))
        written.extend(view[:count])
        return count

    encoder = object.__new__(recording.VP9Encoder)
    encoder.queue = recording.queue.Queue()
    encoder.queue.put(b"1234567")
    encoder.queue.put(None)
    encoder.process = SimpleNamespace(stdin=SimpleNamespace(write=write))
    encoder.first_write = threading.Event()
    encoder.error = None
    encoder.written = 0
    encoder.write_frames()
    assert written == b"1234567"
    assert encoder.written == 1 and encoder.error is None


def test_native_capture_cleanup_is_bounded():
    release = threading.Event()
    source = object.__new__(recording.WindowCaptureSource)
    source.control = SimpleNamespace(stop=lambda: release.wait(1), wait=lambda: None)
    try:
        with pytest.raises(RuntimeError, match="did not stop"):
            source.stop(timeout=0.01)
    finally:
        release.set()


def test_manifest_read_recovers_from_transient_access_conflict(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    state = {"kind": recording.KIND, "schema_version": 1, "session_file": str(path.resolve())}
    recording.write_json(path, state)
    read_text = Path.read_text
    attempts = []

    def read(self, *args, **kwargs):
        attempts.append(self)
        if len(attempts) < 3:
            raise PermissionError("Sharing violation")
        return read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read)
    assert recording.read_session(path) == state
    assert len(attempts) == 3


def test_manifest_read_conflict_has_a_bound_and_path_context(tmp_path, monkeypatch):
    path = tmp_path / "locked.json"
    attempts = []

    def read(self, *args, **kwargs):
        attempts.append(self)
        raise PermissionError("Persistent sharing violation")

    monkeypatch.setattr(Path, "read_text", read)
    with pytest.raises(PermissionError) as error:
        recording.read_session(path)
    assert 1 < len(attempts) <= 20
    assert str(path) in " ".join(getattr(error.value, "__notes__", []))


def test_malformed_manifest_fails_without_retry(tmp_path, monkeypatch):
    path = tmp_path / "bad.json"
    path.write_text("{broken", encoding="utf-8")
    monkeypatch.setattr(recording.time, "sleep", lambda _: pytest.fail("Malformed JSON must not be retried"))
    with pytest.raises(json.JSONDecodeError):
        recording.read_session(path)
