"""A verified window identity shared by every action in a Python workflow."""

from __future__ import annotations

import json
import math
import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
import time
from typing import TypeVar

import frame_tracker
import input_actions
import windows_backend as backend

T = TypeVar("T")


class TargetChangedError(RuntimeError):
    """The original window/process identity can no longer be verified."""


class CalibrationRequired(RuntimeError):
    """Input requires a fresh, inspected screenshot at the current geometry."""


@dataclass(frozen=True)
class TargetIdentity:
    hwnd: int
    pid: int
    exe_path: str
    create_time: float

    def __post_init__(self) -> None:
        if type(self.hwnd) is not int or self.hwnd <= 0 or type(self.pid) is not int or self.pid <= 0:
            raise ValueError("Target identity requires a positive HWND and PID")
        if not isinstance(self.exe_path, str) or not self.exe_path.strip():
            raise ValueError("Target executable identity is unavailable")
        if (isinstance(self.create_time, bool) or not isinstance(self.create_time, (int, float))
                or not math.isfinite(self.create_time) or self.create_time <= 0):
            raise ValueError("Target process creation time is unavailable")


class TargetSession:
    """Serialize this session's actions and reject stale identity or geometry.

    A session never silently retargets or auto-activates. Windows input is global
    and non-atomic: do not run concurrent GUI automation through other sessions.
    Internal page layout changes still require application-specific observation.
    """

    def __init__(self, window: dict, *, artifact_dir: str | Path | None = None) -> None:
        self.identity = TargetIdentity(window.get("hwnd"), window.get("pid"),
                                       window.get("exe_path"), window.get("create_time"))
        self.artifact_dir = Path(artifact_dir) if artifact_dir is not None else None
        self._baseline: tuple[int, ...] | None = None
        self._active_frame: frame_tracker.FrameMetadata | None = None
        self._lock = threading.RLock()
        self._current()

    @property
    def active_frame(self) -> frame_tracker.FrameMetadata | None:
        return self._active_frame

    @classmethod
    def attach(cls, *, hwnd: int | None = None, title: str | None = None,
               proc: str | None = None, artifact_dir: str | Path | None = None) -> TargetSession:
        if hwnd is None and not title and not proc:
            raise ValueError("An explicit window selector is required")
        return cls(backend.require_window(hwnd=hwnd, title=title, proc=proc), artifact_dir=artifact_dir)

    def _current(self) -> dict:
        try:
            window = backend._window_info(self.identity.hwnd)
            backend.assert_window_identity(window, pid=self.identity.pid, exe_path=self.identity.exe_path,
                                           create_time=self.identity.create_time)
        except (RuntimeError, OSError) as exc:
            raise TargetChangedError("Target identity changed or is unavailable; attach a new session") from exc
        return window

    def guard(self) -> None:
        """Reject stale identity/bounds, minimization and keyboard focus on a popup."""
        with self._lock:
            window = self._current()
            if self._baseline is None or tuple(window["rect"]) != self._baseline:
                self._baseline = None
                self._active_frame = None
                raise CalibrationRequired("Capture and inspect a new calibration before input")
            backend._assert_foreground(self.identity.hwnd)

    def _perform(self, operation: Callable[..., T], *args, **kwargs) -> T:
        with self._lock:
            self.guard()
            try:
                result = operation(*args, hwnd=self.identity.hwnd, **kwargs)
            except (Exception, KeyboardInterrupt) as exc:
                try:
                    self.guard()
                except Exception as guard_error:
                    exc.add_note(f"Post-action target validation also failed ({type(guard_error).__name__})")
                raise
            self.guard()
            return result

    def activate(self, *, maximize: bool = False) -> None:
        with self._lock:
            self._current()
            self._baseline = None
            self._active_frame = None
            frame_tracker.clear_active_frame(self.identity.hwnd)
            backend.activate_window(self.identity.hwnd, maximize=maximize)
            self._current()

    def resize(self, x: int, y: int, width: int, height: int) -> tuple[int, int, int, int]:
        with self._lock:
            self._current()
            self._baseline = None
            self._active_frame = None
            frame_tracker.clear_active_frame(self.identity.hwnd)
            actual = backend.resize_window(self.identity.hwnd, x, y, width, height)
            self._current()
            return actual

    def _capture(self, out_path: str | Path, timeout: float) -> dict:
        before = self._current()
        if not backend.capture_window_isolated(self.identity.hwnd, str(out_path), timeout=timeout):
            raise RuntimeError("Window capture failed")
        after = self._current()
        if tuple(before["rect"]) != tuple(after["rect"]):
            self._baseline = None
            self._active_frame = None
            raise CalibrationRequired("Window moved during capture; capture a new baseline")
        return after

    def screenshot(self, out_path: str | Path, *, timeout: float = 5.0) -> Path:
        """Capture the original target without changing the coordinate baseline."""
        with self._lock:
            self._capture(out_path, timeout)
            return Path(out_path)

    def calibrate(self, out_path: str | Path, *, timeout: float = 5.0) -> Path:
        """Set bounds from a fresh screenshot; the caller must inspect it before input."""
        with self._lock:
            self._baseline = None
            self._active_frame = None
            window = self._capture(out_path, timeout)
            w = window["rect"][2] - window["rect"][0]
            h = window["rect"][3] - window["rect"][1]
            meta = frame_tracker.FrameMetadata(
                frame_id=uuid.uuid4().hex,
                hwnd=self.identity.hwnd,
                pid=self.identity.pid,
                exe_path=self.identity.exe_path,
                create_time=self.identity.create_time,
                rect=tuple(window["rect"]),
                size=(w, h),
                timestamp=time.time(),
                image_path=str(Path(out_path).resolve()),
            )
            meta = frame_tracker.bind_frame_image(out_path, meta)
            frame_tracker.save_frame_metadata(out_path, meta)
            frame_tracker.record_active_frame(meta)
            self._active_frame = meta
            self._baseline = tuple(window["rect"])
            return Path(out_path)

    def click(self, x: int, y: int, *, button: str = "left", double: bool = False,
              hold: float = 0.05) -> tuple[int, int]:
        return self._perform(input_actions.click_coords, x, y, relative=True,
                             button=button, double=double, hold=hold)

    def click_box(self, left: int, top: int, right: int, bottom: int, *,
                  button: str = "left", hold: float = 0.05) -> tuple[int, int]:
        """Click the center of a box verified to be within the calibrated baseline."""
        with self._lock:
            self.guard()
            assert self._baseline is not None
            width = self._baseline[2] - self._baseline[0]
            height = self._baseline[3] - self._baseline[1]
            if not (0 <= left < right <= width and 0 <= top < bottom <= height):
                raise ValueError(
                    f"Box ({left}, {top}, {right}, {bottom}) must be nonempty and wholly within "
                    f"calibrated dimensions ({width}x{height})"
                )
            x = (left + right - 1) // 2
            y = (top + bottom - 1) // 2
            return self.click(x, y, button=button, hold=hold)

    def move(self, x: int, y: int, *, steps: int = 1) -> tuple[int, int]:
        return self._perform(input_actions.move_coords, x, y, relative=True, steps=steps)

    def drag(self, x1: int, y1: int, x2: int, y2: int, *, steps: int = 15,
             duration: float = 0.3, button: str = "left", hold: float = 0.0
             ) -> tuple[tuple[int, int], tuple[int, int]]:
        return self._perform(input_actions.drag_coords, x1, y1, x2, y2, relative=True,
                             steps=steps, duration=duration, button=button, hold=hold)

    def scroll(self, *, steps: int = 5, delta: int = 600, direction: str = "down",
               delay: float = 1.2, mode: str = "wheel", at: tuple[int, int] | None = None) -> None:
        # input_actions.scroll_viewport treats `at` as window-relative via _point_in_window.
        self._perform(input_actions.scroll_viewport, steps=steps, delta=delta, direction=direction,
                      delay=delay, mode=mode, at=at)

    def hotkey(self, keys: str) -> None:
        self._perform(input_actions.send_hotkey, keys)

    def type_text(self, text: str, *, method: str = "unicode", allow_clobber: bool = False) -> None:
        self._perform(input_actions.type_text, text, method=method, allow_clobber=allow_clobber)

    def save_failure(self, error: BaseException) -> Path | None:
        """Save bounded target-only evidence, never an unrelated replacement window."""
        if self.artifact_dir is None:
            return None
        self.artifact_dir.mkdir(parents=True, exist_ok=True)
        stem = self.artifact_dir / f"failure-{uuid.uuid4().hex}"
        screenshot = stem.with_suffix(".png")
        metadata = {"target": asdict(self.identity), "error_type": type(error).__name__, "screenshot": None}
        try:
            self.screenshot(screenshot)
            metadata["screenshot"] = str(screenshot)
        except Exception as capture_error:
            metadata["capture_error_type"] = type(capture_error).__name__
        metadata_path = stem.with_suffix(".json")
        metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        return metadata_path
