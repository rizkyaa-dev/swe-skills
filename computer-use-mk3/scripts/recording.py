"""Detached, bounded Windows Graphics Capture sessions encoded as VP9/WebM."""

from __future__ import annotations

import argparse
import ctypes
import inspect
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from ctypes import wintypes

import psutil


KIND = "computer-use-recording"
TERMINAL_STATES = {"completed", "failed"}
HIDDEN_PROCESS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def process_in_job() -> bool:
    if os.name != "nt":
        return False
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
    value = wintypes.BOOL()
    if not kernel.IsProcessInJob(kernel.GetCurrentProcess(), None, ctypes.byref(value)):
        raise ctypes.WinError(ctypes.get_last_error())
    return bool(value.value)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, data: dict) -> None:
    """Publish a complete snapshot; readers never see partially written JSON."""
    temporary = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        for attempt in range(20):
            try:
                os.replace(temporary, path)
                return
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(0.01)
    finally:
        temporary.unlink(missing_ok=True)


def _read_text_retry(path: Path, *, attempts: int = 20, delay: float = 0.01, label: str = "recording manifest") -> str:
    # Windows may briefly deny access while another process replaces a snapshot.
    # Retry only transient access conflicts; missing files and invalid JSON remain errors.
    for attempt in range(attempts):
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError as exc:
            if attempt == attempts - 1:
                exc.add_note(f"Cannot read {label} after {attempts} attempts: {path.resolve()}")
                raise
            time.sleep(delay)
    raise AssertionError("unreachable")


def read_session(path: str | Path) -> dict:
    path = Path(path)
    text = _read_text_retry(path, label="recording manifest")
    data = json.loads(text)
    if data.get("kind") != KIND or data.get("schema_version") != 1:
        raise ValueError("Not a supported computer-use recording session")
    if data.get("session_file") != str(Path(path).resolve()):
        raise ValueError("Session was moved; use its original absolute session path")
    return data


def append_event(session: dict, event: str, **details) -> None:
    payload = {"time": utc_now(), "monotonic": time.monotonic(), "event": event, **details}
    with Path(session["events_file"]).open("ab", buffering=0) as stream:
        stream.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))


def worker_alive(session: dict) -> bool:
    try:
        process = psutil.Process(session["worker_pid"])
        return abs(process.create_time() - session["worker_created_at"]) < 0.1 and process.is_running()
    except (KeyError, psutil.NoSuchProcess):
        return False


def session_status(path: str | Path) -> dict:
    session = read_session(path)
    if session["status"] not in TERMINAL_STATES and not worker_alive(session):
        session = {**session, "status": "failed", "error": "Recorder worker exited without finalizing", "worker_alive": False}
    else:
        session["worker_alive"] = worker_alive(session)
    return session


def resolve_ffmpeg(value: str | None = None) -> str:
    executable = shutil.which(value or "ffmpeg")
    if not executable:
        raise RuntimeError("FFmpeg is missing; install a build with libvpx-vp9 or supply --ffmpeg")
    check = subprocess.run([executable, "-hide_banner", "-encoders"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=15, creationflags=HIDDEN_PROCESS)
    if check.returncode or "libvpx-vp9" not in check.stdout:
        raise RuntimeError("This FFmpeg build does not provide libvpx-vp9")
    return str(Path(executable).resolve())


def _cleanup_failed_start(process, state: dict, reason: str) -> list[str]:
    """Stop only our spawned worker and its children, even if stop publication fails."""
    errors = []
    stop_written = False
    try:
        write_json(Path(state["stop_file"]), {"id": state["id"], "reason": reason})
        stop_written = True
    except Exception as exc:
        errors.append(f"stop request: {exc}")

    children = []
    if process.poll() is None:
        try:
            # Capture child identities before the parent can exit and orphan them.
            children = psutil.Process(process.pid).children(recursive=True)
        except psutil.NoSuchProcess:
            pass  # The owned worker has already exited.
        except Exception as exc:
            errors.append(f"enumerating recorder children: {exc}")
    try:
        process.wait(timeout=5 if stop_written else 0)
    except subprocess.TimeoutExpired:
        pass  # Escalate to the owned process handles below.
    except Exception as exc:
        errors.append(f"waiting for recorder stop: {exc}")

    for child in children:
        try:
            if child.is_running():
                child.kill()
        except psutil.NoSuchProcess:
            pass
        except Exception as exc:
            errors.append(f"stopping recorder child {child.pid}: {exc}")
    try:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
    except Exception as exc:
        errors.append(f"stopping recorder worker {process.pid}: {exc}")
    deadline = time.monotonic() + 5
    for child in children:
        try:
            child.wait(timeout=max(0, deadline - time.monotonic()))
        except psutil.NoSuchProcess:
            pass
        except Exception as exc:
            errors.append(f"waiting for recorder child {child.pid}: {exc}")
    return errors


def start_session(target: dict, out: str, fps=24, crf=28, duration=30.0, ready_timeout=10.0,
                  ffmpeg=None, threads=2, resize_policy="fit", detached=True) -> dict:
    if not 1 <= fps <= 60 or not 0 <= crf <= 63:
        raise ValueError("fps must be 1..60 and crf must be 0..63")
    if not math.isfinite(duration) or not 0 < duration <= 600:
        raise ValueError("duration must be finite and between 0 and 600 seconds")
    if not math.isfinite(ready_timeout) or not 0 < ready_timeout <= 60 or not 1 <= threads <= 16:
        raise ValueError("ready-timeout must be 0..60 seconds and threads must be 1..16")
    if resize_policy not in ("fit", "stop"):
        raise ValueError("resize-policy must be fit or stop")
    try:
        from windows_capture import WindowsCapture  # dependency check before reserving output
    except ImportError as exc:
        raise RuntimeError("Recording requires windows-capture>=2.0.1; install requirements-recording.txt") from exc
    if "window_hwnd" not in inspect.signature(WindowsCapture).parameters:
        raise RuntimeError("windows-capture must support explicit window_hwnd targeting (>=2.0.1)")
    output = Path(out).resolve()
    if output.suffix.lower() != ".webm":
        raise ValueError("Recording output must have a .webm extension")
    executable = resolve_ffmpeg(ffmpeg)
    output.parent.mkdir(parents=True, exist_ok=True)
    state_path = output.with_suffix(".recording.json")
    partial = output.with_name(output.stem + ".partial.webm")
    if output.exists() or partial.exists():
        raise FileExistsError(f"Refusing to overwrite {output} or its partial recording")
    state = {
        "schema_version": 1, "kind": KIND, "id": uuid.uuid4().hex, "status": "starting",
        "session_file": str(state_path), "output": str(output), "partial_file": str(partial),
        "events_file": str(output.with_suffix(".events.jsonl")),
        "stop_file": str(output.with_suffix(".stop.json")),
        "encoder_log": str(output.with_suffix(".encoder.log")),
        "worker_log": str(output.with_suffix(".worker.log")),
        "requested_at": utc_now(), "target": target, "fps": fps, "crf": crf,
        "max_duration": duration, "ffmpeg": executable, "threads": threads, "resize_policy": resize_policy,
        "detached": detached, "controller_in_job": process_in_job(),
    }
    # Exclusive creation also prevents concurrent controllers reserving the same output.
    with state_path.open("x", encoding="utf-8") as stream:
        json.dump(state, stream, ensure_ascii=False, indent=2)
    flags = HIDDEN_PROCESS
    if detached and os.name == "nt":
        # Console detachment alone does not escape a runner's kill-on-close Job Object.
        flags |= subprocess.CREATE_BREAKAWAY_FROM_JOB | subprocess.CREATE_NEW_PROCESS_GROUP
    process = None
    try:
        append_event(state, "start_requested", hwnd=target["hwnd"], fps=fps, crf=crf)
        with Path(state["worker_log"]).open("wb") as log:
            process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--worker", str(state_path)],
                                       stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                       creationflags=flags, close_fds=True)
        deadline = time.monotonic() + ready_timeout
        while time.monotonic() < deadline:
            current = read_session(state_path)
            if current["status"] in {"recording", "completed"}:
                return current
            if current["status"] in TERMINAL_STATES:
                raise RuntimeError(f"Recorder worker failed: {current.get('error')}")
            if process.poll() is not None:
                raise RuntimeError(f"Recorder worker exited during startup; see {state['worker_log']}")
            time.sleep(0.03)
        raise TimeoutError(f"Recorder was not ready within {ready_timeout}s")
    except BaseException as exc:
        detail = str(exc) or type(exc).__name__
        if process is None and detached and state["controller_in_job"] and getattr(exc, "winerror", None) == 5:
            detail = "Runner Job Object forbids detached workers; use --video-out with the action in one CLI invocation"
        reason = "startup_timeout" if isinstance(exc, TimeoutError) else "startup_failed"
        errors = _cleanup_failed_start(process, state, reason) if process is not None else []
        if process is not None:
            try:
                current = read_session(state_path)
                if current.get("id") == state["id"]:
                    state = current
            except Exception as cleanup_error:
                errors.append(f"reading final startup evidence: {cleanup_error}")
        state.update(status="failed", error=detail, stop_reason=reason, finished_at=utc_now())
        if errors:
            state["error"] += "; cleanup: " + "; ".join(errors)
        try:
            write_json(state_path, state)
        except Exception as cleanup_error:
            errors.append(f"publishing startup failure: {cleanup_error}")
        try:
            append_event(state, "startup_failed", error=detail, cleanup_errors=errors)
        except Exception as cleanup_error:
            errors.append(f"logging startup failure: {cleanup_error}")
        message = f"Recording startup failed: {detail}; session: {state_path}"
        if errors:
            message += "; cleanup: " + "; ".join(errors)
        if not isinstance(exc, Exception):
            exc.add_note(message)
            raise
        raise RuntimeError(message) from exc


def stop_session(path: str, timeout=15.0) -> dict:
    if not math.isfinite(timeout) or not 0 < timeout <= 60:
        raise ValueError("stop timeout must be finite and between 0 and 60 seconds")
    state = session_status(path)
    if state["status"] in TERMINAL_STATES:
        return state
    write_json(Path(state["stop_file"]), {"id": state["id"], "reason": "requested"})
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = session_status(path)
        if state["status"] in TERMINAL_STATES:
            return state
        time.sleep(0.05)
    raise RuntimeError(f"Recorder is still finalizing after {timeout}s; inspect record status; session: {path}")


def mark_session(path: str, label: str, **details) -> dict:
    if not label or len(label) > 200:
        raise ValueError("Event label must contain 1..200 characters")
    state = session_status(path)
    if state["status"] != "recording":
        raise RuntimeError(f"Cannot mark a session with status {state['status']}")
    append_event(state, label, **details)
    return {"session_file": state["session_file"], "event": label}


class WindowCaptureSource:
    """Keep only the newest owned frame; native frame views never outlive callbacks."""

    def __init__(self, hwnd: int, fps: int):
        from windows_capture import WindowsCapture
        self.first_frame = threading.Event()
        self.closed = threading.Event()
        self.lock = threading.Lock()
        self.latest = None
        self.received = 0
        self.error = None
        self.capture = WindowsCapture(window_hwnd=hwnd, cursor_capture=True,
                                      minimum_update_interval=max(1, int(1000 / fps)))
        self.capture.frame_handler = self.on_frame
        self.capture.closed_handler = self.on_closed
        self.control = None

    def on_frame(self, frame, control) -> None:
        try:
            owned = frame.frame_buffer.copy(order="C")
            with self.lock:
                self.received += 1
                self.latest = (self.received, owned, frame.timespan)
            self.first_frame.set()
        except Exception as exc:
            self.error = f"Capture callback failed: {exc}"
            self.closed.set()
            control.stop()

    def on_closed(self) -> None:
        self.closed.set()

    def start(self) -> None:
        self.control = self.capture.start_free_threaded()

    def snapshot(self):
        with self.lock:
            return self.latest

    def stop(self, timeout=5.0) -> None:
        if self.control is None:
            return
        errors = []

        def close_capture():
            try:
                self.control.stop()
                self.control.wait()
            except Exception as exc:
                errors.append(exc)

        cleanup = threading.Thread(target=close_capture, name="capture-cleanup", daemon=True)
        cleanup.start()
        cleanup.join(timeout=timeout)
        if cleanup.is_alive():
            raise RuntimeError(f"Native capture did not stop within {timeout} seconds")
        if errors:
            raise RuntimeError(f"Native capture cleanup failed: {errors[0]}") from errors[0]


def fit_frame(frame, width: int, height: int):
    """Letterbox changing window dimensions into a fixed codec canvas."""
    import cv2
    import numpy as np
    source_h, source_w = frame.shape[:2]
    if source_w <= 0 or source_h <= 0 or width <= 0 or height <= 0:
        raise ValueError(f"Frame has non-positive dimensions: source={source_w}x{source_h}, target={width}x{height}")
    if (source_w, source_h) == (width, height):
        return frame
    scale = min(1.0, width / source_w, height / source_h)
    fitted_w, fitted_h = max(1, int(source_w * scale)), max(1, int(source_h * scale))
    if scale < 1:
        frame = cv2.resize(frame, (fitted_w, fitted_h), interpolation=cv2.INTER_AREA)
    canvas = np.zeros((height, width, 4), dtype=np.uint8)
    canvas[:, :, 3] = 255
    x, y = (width - fitted_w) // 2, (height - fitted_h) // 2
    canvas[y:y + fitted_h, x:x + fitted_w] = frame
    return canvas


class VP9Encoder:
    """Bounded asynchronous pipe writer with explicit backpressure failures."""

    def __init__(self, state: dict, width: int, height: int):
        self.queue = queue.Queue(maxsize=4)
        self.first_write = threading.Event()
        self.error = None
        self.written = 0
        self.max_queue_depth = 0
        self.log = Path(state["encoder_log"]).open("wb")
        command = [state["ffmpeg"], "-hide_banner", "-loglevel", "warning", "-n",
                   "-f", "rawvideo", "-pixel_format", "bgra", "-video_size", f"{width}x{height}",
                   "-framerate", str(state["fps"]), "-i", "pipe:0", "-an", "-c:v", "libvpx-vp9",
                   "-b:v", "0", "-crf", str(state["crf"]), "-deadline", "realtime", "-cpu-used", "5",
                   "-row-mt", "1", "-threads", str(state["threads"]), "-lag-in-frames", "0",
                   "-g", str(state["fps"] * 2), "-pix_fmt", "yuv420p", "-f", "webm", state["partial_file"]]
        try:
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                            stderr=self.log, bufsize=0, creationflags=HIDDEN_PROCESS)
        except BaseException:
            self.log.close()
            raise
        self.thread = threading.Thread(target=self.write_frames, name="vp9-pipe-writer", daemon=True)
        self.thread.start()

    def write_frames(self) -> None:
        try:
            while True:
                frame = self.queue.get()
                if frame is None:
                    return
                view = memoryview(frame)
                while view:
                    count = self.process.stdin.write(view)
                    if not count:
                        raise RuntimeError("FFmpeg stdin stopped accepting frame data")
                    view = view[count:]
                self.written += 1
                self.first_write.set()
        except Exception as exc:
            self.error = f"Encoder pipe failed: {exc}"
            self.first_write.set()

    def send(self, frame: bytes) -> None:
        if self.error or self.process.poll() is not None:
            raise RuntimeError(self.error or f"FFmpeg exited with code {self.process.returncode}")
        try:
            self.queue.put_nowait(frame)
        except queue.Full as exc:
            raise RuntimeError("Encoder cannot keep up: bounded frame queue is full; lower FPS/resolution or increase threads") from exc
        self.max_queue_depth = max(self.max_queue_depth, self.queue.qsize())

    def finish(self) -> None:
        try:
            if self.thread.is_alive():
                self.queue.put(None, timeout=3)
                self.thread.join(timeout=8)
            if self.thread.is_alive():
                raise RuntimeError("Encoder writer did not stop within 8 seconds")
            self.process.stdin.close()
            result = self.process.wait(timeout=10)
            if self.error or result:
                raise RuntimeError(self.error or f"FFmpeg exited with code {result}")
        finally:
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait(timeout=5)
            if not self.process.stdin.closed:
                self.process.stdin.close()
            self.thread.join(timeout=2)
            self.log.close()


@dataclass
class _SamplingStats:
    started: float | None = None
    unique_frames: int = 0
    duplicate_frames: int = 0


def _sample_frames(path, state, capture, encoder, width, height, version, payload, stats):
    """Sample at constant frame rate; retain counters even when a sample fails."""
    from windows_backend import u32
    source_w, source_h = state["source_size"]
    last_version = version
    next_tick = stats.started + 1 / state["fps"]
    next_report = stats.started + 1
    last_size = (source_w, source_h)
    while True:
        now = time.monotonic()
        stop_path = Path(state["stop_file"])
        if stop_path.exists():
            request = json.loads(_read_text_retry(stop_path, label="recording stop request"))
            if request.get("id") != state["id"]:
                raise RuntimeError("Stop request does not belong to this session")
            reason = request.get("reason", "requested")
            break
        if capture.error:
            raise RuntimeError(capture.error)
        if capture.closed.is_set() or not u32.IsWindow(state["target"]["hwnd"]):
            reason = "target_closed"
            break
        if u32.IsIconic(state["target"]["hwnd"]):
            reason = "target_minimized"
            break
        if now - stats.started >= state["max_duration"]:
            reason = "duration_limit"
            break
        if now < next_tick:
            time.sleep(min(0.02, next_tick - now))
            continue
        version, image, _ = capture.snapshot()
        source_h, source_w = image.shape[:2]
        if (source_w, source_h) != last_size:
            append_event(state, "resize", source_width=source_w, source_height=source_h)
            last_size = (source_w, source_h)
            if state["resize_policy"] == "stop":
                reason = "target_resized"
                break
        if version != last_version:
            payload = fit_frame(image, width, height).tobytes()
            stats.unique_frames += 1
        else:
            stats.duplicate_frames += 1
        encoder.send(payload)
        last_version = version
        step = 1 / state["fps"]
        next_tick += step
        if next_tick < now:
            next_tick = now + step
        if now >= next_report:
            state.update(encoded_frames=encoder.written, captured_frames=capture.received,
                         unique_sampled_frames=stats.unique_frames, duplicated_frames=stats.duplicate_frames,
                         elapsed_seconds=round(now - stats.started, 3))
            write_json(Path(path), state)
            next_report = now + 1
    return reason


def _finalize_recording(path, state, capture, encoder, stats, reason, failure):
    """Attempt every resource cleanup, regardless of diagnostic I/O failures."""
    errors = [failure] if failure else []
    state.update(status="stopping", stop_reason=reason)
    try:
        write_json(Path(path), state)
    except Exception as exc:
        errors.append(f"Stopping status persistence: {type(exc).__name__}: {exc}")
    for resource, method, label in ((capture, "stop", "Capture cleanup"),
                                    (encoder, "finish", "Encoder finalization")):
        if resource is not None:
            try:
                getattr(resource, method)()
            except Exception as exc:
                errors.append(f"{label}: {type(exc).__name__}: {exc}")
    failure = "; ".join(errors) or None
    state.update(status="failed" if failure else "completed", error=failure, finished_at=utc_now(),
                 encoded_frames=encoder.written if encoder else 0,
                 captured_frames=capture.received if capture else 0,
                 unique_sampled_frames=stats.unique_frames, duplicated_frames=stats.duplicate_frames,
                 max_queue_depth=encoder.max_queue_depth if encoder else 0,
                 video_duration_seconds=round((encoder.written if encoder else 0) / state["fps"], 3),
                 elapsed_seconds=round(time.monotonic() - stats.started, 3) if stats.started is not None else 0)
    partial = Path(state["partial_file"])
    if not failure and partial.is_file() and encoder and encoder.written:
        try:
            # Windows rename refuses an existing destination; never overwrite recordings.
            partial.rename(state["output"])
            state["file_bytes"] = Path(state["output"]).stat().st_size
        except OSError as exc:
            state.update(status="failed", error=f"Output finalization failed: {exc}")
    elif not failure:
        state.update(status="failed", error="No encoded video was produced")
    try:
        append_event(state, "finished", status=state["status"], reason=reason, error=state["error"])
    except Exception as exc:
        errors = [state["error"]] if state["error"] else []
        errors.append(f"Final event logging: {type(exc).__name__}: {exc}")
        state.update(status="failed", error="; ".join(errors))
    try:
        write_json(Path(path), state)
    except Exception as exc:
        errors = [state["error"]] if state["error"] else []
        errors.append(f"Final status persistence: {type(exc).__name__}: {exc}")
        state.update(status="failed", error="; ".join(errors))
    if state["error"]:
        print(f"ERROR: Recording failed: {state['error']}", file=sys.stderr)


def run_worker(path: str) -> int:
    from windows_backend import _process_identity, _require_usable, assert_window_identity, ensure_desktop, u32
    state = read_session(path)
    state.update(worker_pid=os.getpid(), worker_created_at=psutil.Process().create_time(), worker_in_job=process_in_job())
    capture = encoder = None
    failure = None
    stats = _SamplingStats()
    reason = "unknown"
    try:
        write_json(Path(path), state)
        ensure_desktop()
        _require_usable(state["target"]["hwnd"])
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(state["target"]["hwnd"], ctypes.byref(pid))
        if pid.value != state["target"]["pid"]:
            raise RuntimeError("Target HWND was reused by a different process before capture started")
        expected_exe = state["target"].get("exe_path")
        expected_ct = state["target"].get("create_time")
        if expected_exe is not None or expected_ct is not None:
            ident = _process_identity(pid.value)
            assert_window_identity({"pid": pid.value, **ident}, pid=state["target"]["pid"],
                                   exe_path=expected_exe, create_time=expected_ct)
        capture = WindowCaptureSource(state["target"]["hwnd"], state["fps"])
        capture.start()
        if not capture.first_frame.wait(timeout=5):
            raise RuntimeError(capture.error or "Windows Graphics Capture produced no frame within 5 seconds")
        version, image, _ = capture.snapshot()
        source_h, source_w = image.shape[:2]
        width, height = source_w + source_w % 2, source_h + source_h % 2
        state.update(width=width, height=height, source_size=[source_w, source_h])
        encoder = VP9Encoder(state, width, height)
        payload = fit_frame(image, width, height).tobytes()
        encoder.send(payload)
        if not encoder.first_write.wait(timeout=5) or encoder.error:
            raise RuntimeError(encoder.error or "Encoder did not accept its first frame within 5 seconds")
        stats.unique_frames = 1
        stats.started = time.monotonic()
        state.update(status="recording", ready_at=utc_now(), started_monotonic=stats.started,
                     encoder_pid=encoder.process.pid)
        write_json(Path(path), state)
        append_event(state, "ready", width=width, height=height)
        reason = _sample_frames(path, state, capture, encoder, width, height, version, payload, stats)
    except Exception as exc:
        failure = f"{type(exc).__name__}: {exc}"
        reason = "error"
    finally:
        _finalize_recording(path, state, capture, encoder, stats, reason, failure)
    return 1 if state["status"] == "failed" else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", required=True)
    args = parser.parse_args()
    return run_worker(args.worker)


if __name__ == "__main__":
    raise SystemExit(main())
