"""Targeted mouse and keyboard actions with focus guards and guaranteed releases."""

from __future__ import annotations

import ctypes
import math
import struct
import time
from ctypes import wintypes

import clipboard

from windows_backend import (
    INPUT,
    KEYEVENTF_UNICODE,
    KEY_MAP,
    MOUSEEVENTF_ABSOLUTE,
    MOUSEEVENTF_LEFTDOWN,
    MOUSEEVENTF_LEFTUP,
    MOUSEEVENTF_MIDDLEDOWN,
    MOUSEEVENTF_MIDDLEUP,
    MOUSEEVENTF_MOVE,
    MOUSEEVENTF_RIGHTDOWN,
    MOUSEEVENTF_RIGHTUP,
    MOUSEEVENTF_VIRTUALDESK,
    MOUSEEVENTF_WHEEL,
    SM_CXVIRTUALSCREEN,
    SM_CYVIRTUALSCREEN,
    SM_XVIRTUALSCREEN,
    SM_YVIRTUALSCREEN,
    UNICODE_SETTLE_S,
    VK_CONTROL,
    VK_NEXT,
    VK_PRIOR,
    VK_RETURN,
    VK_SHIFT,
    VK_TAB,
    _assert_foreground,
    _assert_point_on,
    _describe,
    _foreground,
    _key_input,
    _mouse_input,
    _require_usable,
    _send_inputs,
    activate_window,
    ensure_desktop,
    get_window_rect,
    u32,
)


def _point_in_window(hwnd, rel_x: int, rel_y: int) -> tuple[int, int]:
    l, t, r, b = get_window_rect(hwnd)
    if not (0 <= rel_x < r - l and 0 <= rel_y < b - t):
        raise ValueError(f"Relative point ({rel_x}, {rel_y}) is outside {_describe(hwnd)} ({r - l}x{b - t})")
    return l + rel_x, t + rel_y


def _move_cursor(x: int, y: int) -> None:
    if not u32.SetCursorPos(x, y):
        raise RuntimeError(f"SetCursorPos({x}, {y}) failed (error {ctypes.get_last_error()})")


def _get_cursor_pos() -> tuple[int, int]:
    pt = wintypes.POINT()
    if not u32.GetCursorPos(ctypes.byref(pt)):
        raise RuntimeError(f"GetCursorPos failed (error {ctypes.get_last_error()})")
    return pt.x, pt.y


def _normalize_coords(sx: int, sy: int) -> tuple[int, int]:
    """Convert screen coordinates to normalized absolute mouse coordinates (0..65535)."""
    vx = u32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = u32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = u32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    vh = u32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    if vw <= 0 or vh <= 0:
        return 0, 0
    nx = int(((sx - vx + 0.5) * 65536) / vw)
    ny = int(((sy - vy + 0.5) * 65536) / vh)
    return max(0, min(65535, nx)), max(0, min(65535, ny))


def move_coords(x: int, y: int, hwnd=None, relative: bool = False, steps: int = 1) -> tuple[int, int]:
    """Move cursor to (x, y) with hardware-level absolute pointer coordinates.

    With hwnd, coordinates can be window-relative (relative=True) and verified.
    Interpolates over `steps` increments.
    Returns screen coords (sx, sy).
    """
    ensure_desktop()
    if relative and hwnd is None:
        raise ValueError("Relative coordinates require a target window")
    sx, sy = x, y
    rx, ry = x, y
    if hwnd is not None:
        _require_usable(hwnd)
        if relative:
            sx, sy = _point_in_window(hwnd, rx, ry)
        else:
            l, t, _, _ = get_window_rect(hwnd)
            rx, ry = x - l, y - t
        _assert_point_on(hwnd, sx, sy)

    abs_flags = MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK

    if steps <= 1:
        _move_cursor(sx, sy)
        if hwnd is not None:
            _require_usable(hwnd)
            for _ in range(5):
                if relative:
                    cur_sx, cur_sy = _point_in_window(hwnd, rx, ry)
                else:
                    cur_l, cur_t, _, _ = get_window_rect(hwnd)
                    cur_sx, cur_sy = cur_l + rx, cur_t + ry
                if (cur_sx, cur_sy) == (sx, sy):
                    break
                sx, sy = cur_sx, cur_sy
                _move_cursor(sx, sy)
                time.sleep(0.02)
            _assert_point_on(hwnd, sx, sy)
        nx, ny = _normalize_coords(sx, sy)
        _send_inputs([_mouse_input(MOUSEEVENTF_MOVE | abs_flags, 0, nx, ny)])
    else:
        start_x, start_y = _get_cursor_pos()
        for i in range(1, steps + 1):
            if hwnd is not None:
                if relative:
                    sx, sy = _point_in_window(hwnd, rx, ry)
                else:
                    cur_l, cur_t, _, _ = get_window_rect(hwnd)
                    sx, sy = cur_l + rx, cur_t + ry
            t = i / steps
            cx = int(start_x + (sx - start_x) * t)
            cy = int(start_y + (sy - start_y) * t)
            _move_cursor(cx, cy)
            nx, ny = _normalize_coords(cx, cy)
            _send_inputs([_mouse_input(MOUSEEVENTF_MOVE | abs_flags, 0, nx, ny)])
            time.sleep(0.01)

        if hwnd is not None:
            _require_usable(hwnd)
            for _ in range(5):
                if relative:
                    cur_sx, cur_sy = _point_in_window(hwnd, rx, ry)
                else:
                    cur_l, cur_t, _, _ = get_window_rect(hwnd)
                    cur_sx, cur_sy = cur_l + rx, cur_t + ry
                if (cur_sx, cur_sy) == (sx, sy):
                    break
                sx, sy = cur_sx, cur_sy
                _move_cursor(sx, sy)
                time.sleep(0.02)
            _assert_point_on(hwnd, sx, sy)
            nx, ny = _normalize_coords(sx, sy)
            _send_inputs([_mouse_input(MOUSEEVENTF_MOVE | abs_flags, 0, nx, ny)])

    return sx, sy


def click_coords(x: int, y: int, hwnd=None, relative: bool = False,
                 button: str = "left", double: bool = False, hold: float = 0.05) -> tuple[int, int]:
    """Click a point with hardware-level absolute pointer coordinates.

    With hwnd, refuses if the point is covered by another window.
    Supports button='left'|'right'|'middle', double=True, and customizable hold duration.
    Returns screen coords.
    """
    button = button.lower()
    btn_flags = {
        "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
        "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
        "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
    }
    if button not in btn_flags:
        raise ValueError(f"Invalid button {button!r}, must be 'left', 'right', or 'middle'")
    if not math.isfinite(hold) or hold < 0:
        raise ValueError("hold must be finite and >= 0")

    down_flag, up_flag = btn_flags[button]
    abs_flags = MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK

    ensure_desktop()
    if relative and hwnd is None:
        raise ValueError("Relative coordinates require a target window")
    sx, sy = x, y
    rx, ry = x, y
    if hwnd is not None:
        _require_usable(hwnd)
        if relative:
            sx, sy = _point_in_window(hwnd, rx, ry)
        else:
            l, t, _, _ = get_window_rect(hwnd)
            rx, ry = x - l, y - t
        _assert_point_on(hwnd, sx, sy)
    _move_cursor(sx, sy)
    time.sleep(0.05)

    if hwnd is not None:
        _require_usable(hwnd)
        # Compensate for in-flight window drift / movement before button-down
        for _ in range(5):
            if relative:
                cur_sx, cur_sy = _point_in_window(hwnd, rx, ry)
            else:
                cur_l, cur_t, _, _ = get_window_rect(hwnd)
                cur_sx, cur_sy = cur_l + rx, cur_t + ry
            if (cur_sx, cur_sy) == (sx, sy):
                break
            sx, sy = cur_sx, cur_sy
            _move_cursor(sx, sy)
            time.sleep(0.02)
        _assert_point_on(hwnd, sx, sy)

    nx, ny = _normalize_coords(sx, sy)
    # Send absolute move so decoupled compositors (Firefox/Chromium/canvas) register exact position
    _send_inputs([_mouse_input(MOUSEEVENTF_MOVE | abs_flags, 0, nx, ny)])

    _send_inputs([_mouse_input(down_flag | abs_flags, 0, nx, ny)])
    try:
        time.sleep(max(0.01, hold))
    finally:
        _send_inputs([_mouse_input(up_flag | abs_flags, 0, nx, ny)])  # never leave the button held

    if double:
        time.sleep(0.05)
        if hwnd is not None:
            _require_usable(hwnd)
            _assert_point_on(hwnd, sx, sy)
        _send_inputs([_mouse_input(down_flag | abs_flags, 0, nx, ny)])
        try:
            time.sleep(max(0.01, hold))
        finally:
            _send_inputs([_mouse_input(up_flag | abs_flags, 0, nx, ny)])

    return sx, sy


def drag_coords(x1: int, y1: int, x2: int, y2: int, hwnd=None, relative: bool = False,
                steps: int = 15, duration: float = 0.3,
                button: str = "left", hold: float = 0.0) -> tuple[tuple[int, int], tuple[int, int]]:
    """Drag from (x1, y1) to (x2, y2) with specified mouse button held.

    With hwnd and relative=True, coordinates are relative to hwnd's visible frame.
    Interpolates over `steps` increments over `duration` seconds.
    If `hold > 0`, maintains button-down state at destination with heartbeat events
    before releasing.
    Returns ((sx1, sy1), (sx2, sy2)).
    """
    button = button.lower()
    btn_flags = {
        "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
        "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
        "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
    }
    if button not in btn_flags:
        raise ValueError(f"Invalid button {button!r}, must be 'left', 'right', or 'middle'")
    if not math.isfinite(hold) or hold < 0:
        raise ValueError("hold must be finite and >= 0")
    if steps < 1 or not math.isfinite(duration) or duration < 0:
        raise ValueError("steps must be >= 1 and duration must be finite and >= 0")

    ensure_desktop()
    if relative and hwnd is None:
        raise ValueError("Relative coordinates require a target window")

    sx1, sy1 = x1, y1
    sx2, sy2 = x2, y2
    if hwnd is not None:
        _require_usable(hwnd)
        if relative:
            sx1, sy1 = _point_in_window(hwnd, x1, y1)
            sx2, sy2 = _point_in_window(hwnd, x2, y2)
        _assert_point_on(hwnd, sx1, sy1)
        _assert_point_on(hwnd, sx2, sy2)

    down_flag, up_flag = btn_flags[button]
    abs_flags = MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK

    _move_cursor(sx1, sy1)
    nx1, ny1 = _normalize_coords(sx1, sy1)
    _send_inputs([_mouse_input(MOUSEEVENTF_MOVE | abs_flags, 0, nx1, ny1)])
    time.sleep(0.05)

    if hwnd is not None:
        _require_usable(hwnd)
        if relative:
            sx1, sy1 = _point_in_window(hwnd, x1, y1)
            _move_cursor(sx1, sy1)
            nx1, ny1 = _normalize_coords(sx1, sy1)
        _assert_point_on(hwnd, sx1, sy1)
    _send_inputs([_mouse_input(down_flag | abs_flags, 0, nx1, ny1)])
    step_count = max(1, steps)
    sleep_per_step = max(0.005, duration / step_count) if duration > 0 else 0.01

    try:
        for i in range(1, step_count + 1):
            if hwnd is not None:
                _require_usable(hwnd)
                if relative:
                    sx1, sy1 = _point_in_window(hwnd, x1, y1)
                    sx2, sy2 = _point_in_window(hwnd, x2, y2)
            t = i / step_count
            cur_x = int(sx1 + (sx2 - sx1) * t)
            cur_y = int(sy1 + (sy2 - sy1) * t)
            if hwnd is not None:
                _assert_point_on(hwnd, cur_x, cur_y)
            _move_cursor(cur_x, cur_y)
            cx, cy = _normalize_coords(cur_x, cur_y)
            _send_inputs([_mouse_input(MOUSEEVENTF_MOVE | abs_flags, 0, cx, cy)])
            time.sleep(sleep_per_step)

        if hold > 0:
            deadline = time.monotonic() + hold
            nx2, ny2 = _normalize_coords(sx2, sy2)
            while time.monotonic() < deadline:
                if hwnd is not None:
                    _require_usable(hwnd)
                    if relative:
                        sx2, sy2 = _point_in_window(hwnd, x2, y2)
                        nx2, ny2 = _normalize_coords(sx2, sy2)
                    _assert_point_on(hwnd, sx2, sy2)
                # Send periodic heartbeat move event so UI framework maintains active drag
                _send_inputs([_mouse_input(MOUSEEVENTF_MOVE | abs_flags, 0, nx2, ny2)])
                time.sleep(min(0.05, max(0.005, deadline - time.monotonic())))
    finally:
        # Release at the actual pointer location, including aborted drags.
        _send_inputs([_mouse_input(up_flag)])

    return (sx1, sy1), (sx2, sy2)



def scroll_viewport(hwnd=None, steps=5, delta=600, direction="down", delay=1.2, mode="wheel", at=None) -> None:
    """Scroll without clicking.

    mode="wheel": hovers the cursor over the target (window center, or `at` window-relative
    point) and sends wheel events; wheel input goes to the window under the cursor.
    mode="keys": activates the target and sends Page Down/Up to the focused control.
    Without hwnd, wheel scrolls at the current cursor position and keys go to the foreground window.
    """
    if direction not in ("down", "up"):
        raise ValueError(f"direction must be 'down' or 'up', got {direction!r}")
    if steps < 1:
        raise ValueError("steps must be >= 1")
    if not math.isfinite(delay) or delay < 0:
        raise ValueError("delay must be finite and >= 0")
    ensure_desktop()

    if mode == "wheel":
        if delta <= 0:
            raise ValueError("delta must be > 0 (direction sets the sign)")
        if hwnd is not None:
            _require_usable(hwnd)
            l, t, r, b = get_window_rect(hwnd)
            px, py = _point_in_window(hwnd, *at) if at else (l + (r - l) // 2, t + (b - t) // 2)
            _assert_point_on(hwnd, px, py)
            _move_cursor(px, py)
            time.sleep(0.1)
        elif at is not None:
            raise ValueError("A hover point requires a target window")
        wheel = -abs(delta) if direction == "down" else abs(delta)
        step_inputs = [_mouse_input(MOUSEEVENTF_WHEEL, wheel)]
    elif mode == "keys":
        if hwnd is not None:
            activate_window(hwnd)
        vk = VK_NEXT if direction == "down" else VK_PRIOR
        step_inputs = [_key_input(vk), _key_input(vk, up=True)]
    else:
        raise ValueError(f"mode must be 'wheel' or 'keys', got {mode!r}")

    for i in range(steps):
        if hwnd is not None:
            _require_usable(hwnd)
            if mode == "keys":
                _assert_foreground(hwnd)
            else:
                l, t, r, b = get_window_rect(hwnd)
                px, py = _point_in_window(hwnd, *at) if at else ((l + r) // 2, (t + b) // 2)
                _assert_point_on(hwnd, px, py)
                _move_cursor(px, py)
        _send_inputs(step_inputs)
        if i < steps - 1:
            time.sleep(delay)


# ---------------------------------------------------------------------------
# Keyboard input
# ---------------------------------------------------------------------------
def _parse_hotkey(hotkey_str: str) -> list[int]:
    parts = [p.strip().lower() for p in hotkey_str.split("+")]
    if not parts or any(not p for p in parts):
        raise ValueError(f"Malformed hotkey {hotkey_str!r}; use names like 'ctrl+shift+t', 'enter', 'f5'")
    vks: list[int] = []
    for p in parts:
        if p in KEY_MAP:
            vks.append(KEY_MAP[p])
        elif len(p) == 1 and p.isascii() and p.isalnum():
            vks.append(ord(p.upper()))
        elif len(p) == 1:
            res = u32.VkKeyScanW(p)
            if res == -1:
                raise ValueError(f"Key {p!r} does not exist on the current keyboard layout")
            shift_state = (res >> 8) & 0xFF
            if shift_state & ~0x01:
                raise ValueError(f"Key {p!r} needs Ctrl/Alt (AltGr) on this layout; send it via 'type' instead")
            if shift_state & 0x01 and VK_SHIFT not in vks:
                vks.append(VK_SHIFT)
            vks.append(res & 0xFF)
        else:
            raise ValueError(f"Unknown key {p!r}. Known names: {', '.join(sorted(KEY_MAP))}")
    return vks


def send_hotkey(hotkey_str: str, hwnd=None) -> None:
    """Press keys in order, release in reverse. Keys are always released, even on failure."""
    vks = _parse_hotkey(hotkey_str)
    ensure_desktop()
    target = hwnd if hwnd is not None else _foreground()
    _assert_foreground(target)
    pressed: list[int] = []
    prior_exc = None
    try:
        for vk in vks:
            _assert_foreground(target)
            _send_inputs([_key_input(vk)])
            pressed.append(vk)
            time.sleep(0.02)
        time.sleep(0.05)
    except BaseException as exc:
        prior_exc = exc
        raise
    finally:
        release_errors = []
        for vk in reversed(pressed):
            try:
                _send_inputs([_key_input(vk, up=True)])
            except Exception as exc:
                release_errors.append(f"VK {vk}: {exc}")
            time.sleep(0.02)
        if release_errors:
            raise RuntimeError("Hotkey release failures: " + "; ".join(release_errors)) from prior_exc


def _unicode_char_events(ch: str) -> list[INPUT]:
    if ch == "\n":
        return [_key_input(VK_RETURN), _key_input(VK_RETURN, up=True)]
    if ch == "\t":
        return [_key_input(VK_TAB), _key_input(VK_TAB, up=True)]
    units = [u for (u,) in struct.iter_unpack("<H", ch.encode("utf-16-le"))]
    # Surrogate pairs: both halves down, then both up, so the app sees one code point.
    downs = [_key_input(scan=u, flags=KEYEVENTF_UNICODE) for u in units]
    ups = [_key_input(scan=u, flags=KEYEVENTF_UNICODE, up=True) for u in units]
    return downs + ups


def _type_unicode(text: str, hwnd=None) -> None:
    for ch in text.replace("\r\n", "\n").replace("\r", "\n"):
        # Large queued batches keep flowing after an application changes focus.
        # Keep one Unicode character (including its surrogate pair) together.
        _assert_foreground(hwnd)
        _send_inputs(_unicode_char_events(ch))
        time.sleep(UNICODE_SETTLE_S)


def type_text(text: str, method: str = "unicode", allow_clobber: bool = False, hwnd=None) -> None:
    """Type into the focused control.

    method="unicode" (default): SendInput KEYEVENTF_UNICODE; layout-independent, clipboard untouched.
    method="paste": clipboard + Ctrl+V for apps that ignore Unicode injection; the previous
    clipboard text is restored afterwards.
    """
    if not text:
        raise ValueError("text must not be empty")
    ensure_desktop()
    target = hwnd if hwnd is not None else _foreground()
    _assert_foreground(target)
    if method == "unicode":
        _type_unicode(text, target)
    elif method == "paste":
        _type_paste(text, allow_clobber, target)
    else:
        raise ValueError(f"method must be 'unicode' or 'paste', got {method!r}")


def _type_paste(text: str, allow_clobber: bool, hwnd=None) -> None:
    def inject_paste():
        _assert_foreground(hwnd)
        try:
            _send_inputs([_key_input(VK_CONTROL), _key_input(ord("V")),
                          _key_input(ord("V"), up=True), _key_input(VK_CONTROL, up=True)])
        except BaseException as paste_exc:
            errors = []
            for vk in (ord("V"), VK_CONTROL):
                try:
                    _send_inputs([_key_input(vk, up=True)])
                except Exception as release_exc:
                    errors.append(str(release_exc))
            if errors:
                raise RuntimeError("Paste key cleanup failed: " + "; ".join(errors)) from paste_exc
            raise
    clipboard.paste_text(text, allow_clobber, inject_paste)

