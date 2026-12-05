"""Frame and observation tracking across screenshots and input actions."""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class FrameMetadata:
    frame_id: str
    hwnd: int
    pid: int
    exe_path: str
    create_time: float
    rect: tuple[int, int, int, int]
    size: tuple[int, int]
    timestamp: float
    image_path: str | None = None
    image_hash: str | None = None

    def __post_init__(self) -> None:
        if type(self.hwnd) is not int or self.hwnd <= 0:
            raise ValueError("Frame metadata requires a positive HWND")
        if type(self.pid) is not int or self.pid <= 0:
            raise ValueError("Frame metadata requires a positive PID")
        if not isinstance(self.exe_path, str) or not self.exe_path.strip():
            raise ValueError("Target executable identity is required for frame tracking")
        if not math.isfinite(self.create_time) or self.create_time <= 0:
            raise ValueError("Target process creation time is required")
        if len(self.rect) != 4 or not all(type(v) is int for v in self.rect):
            raise ValueError("Frame rect must be a 4-tuple of integers (left, top, right, bottom)")
        if len(self.size) != 2 or not all(type(v) is int and v > 0 for v in self.size):
            raise ValueError("Frame size must be a 2-tuple of positive integers (width, height)")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FrameMetadata:
        rect = tuple(data["rect"])
        size = tuple(data["size"])
        return cls(
            frame_id=str(data["frame_id"]),
            hwnd=int(data["hwnd"]),
            pid=int(data["pid"]),
            exe_path=str(data["exe_path"]),
            create_time=float(data["create_time"]),
            rect=rect,  # type: ignore[arg-type]
            size=size,  # type: ignore[arg-type]
            timestamp=float(data.get("timestamp", time.time())),
            image_path=data.get("image_path"),
            image_hash=data.get("image_hash"),
        )


def _get_active_frame_dir() -> Path:
    temp_dir = Path(tempfile.gettempdir()) / "mk3_active_frames"
    temp_dir.mkdir(parents=True, exist_ok=True)
    return temp_dir


def _active_frame_file(hwnd: int) -> Path:
    return _get_active_frame_dir() / f"hwnd_{hwnd}.json"


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def bind_frame_image(image_path: str | Path, meta: FrameMetadata) -> FrameMetadata:
    """Return a FrameMetadata bound to the resolved image path and its SHA-256 hash."""
    img_p = Path(image_path).resolve()
    img_hash = _hash_file(img_p) if img_p.is_file() else meta.image_hash
    return replace(meta, image_path=str(img_p), image_hash=img_hash)


def save_frame_metadata(image_path: str | Path, meta: FrameMetadata) -> Path:
    """Save sidecar JSON metadata alongside the screenshot image."""
    img_p = Path(image_path).resolve()
    sidecar_p = img_p.with_suffix(img_p.suffix + ".meta.json")
    bound = bind_frame_image(img_p, meta)
    _write_json_atomic(sidecar_p, bound.to_dict())
    return sidecar_p


def load_frame_metadata(image_path: str | Path) -> FrameMetadata | None:
    """Load sidecar JSON metadata if available and valid against image bytes."""
    img_p = Path(image_path).resolve()
    if not img_p.is_file():
        return None
    sidecar_p = img_p.with_suffix(img_p.suffix + ".meta.json")
    if not sidecar_p.is_file():
        return None
    try:
        data = json.loads(sidecar_p.read_text(encoding="utf-8"))
        meta = FrameMetadata.from_dict(data)
    except (json.JSONDecodeError, KeyError, ValueError, TypeError, OSError):
        return None

    # Verify that image bytes match recorded image_hash
    if meta.image_hash is not None:
        actual_hash = _hash_file(img_p)
        if actual_hash != meta.image_hash:
            return None
    return meta


def record_active_frame(meta: FrameMetadata) -> None:
    """Record this frame as the latest active frame for this window HWND."""
    try:
        fpath = _active_frame_file(meta.hwnd)
        _write_json_atomic(fpath, meta.to_dict())
    except OSError:
        pass


def get_active_frame(hwnd: int) -> FrameMetadata | None:
    """Retrieve the latest active frame for the given HWND if valid."""
    try:
        fpath = _active_frame_file(hwnd)
        if not fpath.is_file():
            return None
        data = json.loads(fpath.read_text(encoding="utf-8"))
        return FrameMetadata.from_dict(data)
    except (OSError, json.JSONDecodeError, KeyError, ValueError, TypeError):
        return None


def clear_active_frame(hwnd: int | None = None) -> None:
    """Clear recorded frame when geometry or window lifecycle changes."""
    try:
        if hwnd is None:
            active_dir = _get_active_frame_dir()
            if active_dir.exists():
                for p in active_dir.glob("*.json"):
                    p.unlink(missing_ok=True)
        else:
            fpath = _active_frame_file(hwnd)
            if fpath.exists():
                fpath.unlink(missing_ok=True)
    except OSError:
        pass


def _same_exe_path(actual: str, expected: str) -> bool:
    if actual == expected:
        return True
    try:
        return os.path.samefile(actual, expected)
    except (OSError, ValueError):
        return os.path.normcase(os.path.normpath(actual)) == os.path.normcase(os.path.normpath(expected))


def validate_frame_alignment(
    target_info: dict,
    frame: FrameMetadata | None,
    *,
    require_geometry_match: bool = True,
) -> None:
    """Verify that current window state still aligns with the observed frame.

    Raises RuntimeError or ValueError if identity or geometry has diverged.
    """
    if frame is None:
        raise ValueError("A valid observed frame is required for frame-bound validation")

    # Check HWND
    if target_info.get("hwnd") is None or target_info["hwnd"] != frame.hwnd:
        raise RuntimeError(
            f"Target HWND changed (expected {frame.hwnd}, found {target_info.get('hwnd')})"
        )

    # Check PID
    if target_info.get("pid") is None or target_info["pid"] != frame.pid:
        raise RuntimeError(
            f"Target PID changed (expected {frame.pid}, found {target_info.get('pid')})"
        )

    # Check executable path (filesystem identity / case-normalized fallback)
    actual_exe = target_info.get("exe_path")
    if actual_exe is None or not _same_exe_path(actual_exe, frame.exe_path):
        raise RuntimeError(
            f"Target executable path changed (expected {frame.exe_path!r}, found {actual_exe!r})"
        )

    # Check process create_time (matching assert_window_identity's 1 ms tolerance)
    actual_ct = target_info.get("create_time")
    if actual_ct is None or not math.isfinite(actual_ct) or abs(actual_ct - frame.create_time) > 0.001:
        raise RuntimeError(
            f"Target process creation time changed (expected {frame.create_time}, found {actual_ct})"
        )

    # Check window rect (origin & bounds)
    if "rect" in target_info:
        curr_rect = tuple(target_info["rect"])
        if curr_rect != frame.rect:
            raise RuntimeError(
                f"Window position/rect changed since frame was captured: expected {frame.rect}, actual {curr_rect}"
            )

    # Check image bytes match recorded hash; missing image cannot verify integrity
    if frame.image_path and frame.image_hash:
        img_p = Path(frame.image_path)
        if not img_p.is_file():
            raise RuntimeError(
                f"Frame image is missing or unreadable: {frame.image_path}"
            )
        curr_hash = _hash_file(img_p)
        if curr_hash != frame.image_hash:
            raise RuntimeError(
                f"Frame image bytes do not match recorded metadata: {frame.image_path}"
            )

    # Check size match
    if require_geometry_match and "size" in target_info:
        curr_w, curr_h = target_info["size"]
        exp_w, exp_h = frame.size
        if (curr_w, curr_h) != (exp_w, exp_h):
            raise RuntimeError(
                f"Window geometry changed since frame was captured: expected {exp_w}x{exp_h}, "
                f"actual current window is {curr_w}x{curr_h}. A fresh screenshot is required."
            )
