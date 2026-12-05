"""Win32 boundary: desktop binding, windows, native input primitives, and screenshots."""

from __future__ import annotations

import ctypes
import math
import os
import struct
import subprocess
import sys
import time
import uuid
from ctypes import wintypes
from pathlib import Path

import psutil
from PIL import Image

# Win32 bindings
# ---------------------------------------------------------------------------
# Private WinDLL instances: prototypes set here cannot leak into other modules, and
# use_last_error makes ctypes.get_last_error() reliable after each call.
u32 = ctypes.WinDLL("user32", use_last_error=True)
g32 = ctypes.WinDLL("gdi32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

ULONG_PTR = ctypes.c_size_t


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
                ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
                ("rcCaret", wintypes.RECT)]


WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _bind(dll, name, restype, *argtypes):
    fn = getattr(dll, name)
    fn.restype = restype
    fn.argtypes = list(argtypes)


# Explicit prototypes: without them ctypes truncates 64-bit handles to c_int.
_bind(u32, "OpenInputDesktop", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_bind(u32, "GetThreadDesktop", wintypes.HANDLE, wintypes.DWORD)
_bind(u32, "SetThreadDesktop", wintypes.BOOL, wintypes.HANDLE)
_bind(u32, "CloseDesktop", wintypes.BOOL, wintypes.HANDLE)
_bind(u32, "GetUserObjectInformationW", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int,
      wintypes.LPWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
_bind(u32, "EnumWindows", wintypes.BOOL, WNDENUMPROC, wintypes.LPARAM)
_bind(u32, "IsWindow", wintypes.BOOL, wintypes.HWND)
_bind(u32, "IsWindowVisible", wintypes.BOOL, wintypes.HWND)
_bind(u32, "IsIconic", wintypes.BOOL, wintypes.HWND)
_bind(u32, "IsZoomed", wintypes.BOOL, wintypes.HWND)
_bind(u32, "GetWindowTextLengthW", ctypes.c_int, wintypes.HWND)
_bind(u32, "GetWindowTextW", ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
_bind(u32, "GetClassNameW", ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
_bind(u32, "GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
_bind(u32, "GetWindowRect", wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.RECT))
_bind(u32, "GetForegroundWindow", wintypes.HWND)
_bind(u32, "GetGUIThreadInfo", wintypes.BOOL, wintypes.DWORD, ctypes.POINTER(GUITHREADINFO))
_bind(u32, "SetForegroundWindow", wintypes.BOOL, wintypes.HWND)
_bind(u32, "BringWindowToTop", wintypes.BOOL, wintypes.HWND)
_bind(u32, "ShowWindow", wintypes.BOOL, wintypes.HWND, ctypes.c_int)
_bind(u32, "AttachThreadInput", wintypes.BOOL, wintypes.DWORD, wintypes.DWORD, wintypes.BOOL)
_bind(u32, "SetWindowPos", wintypes.BOOL, wintypes.HWND, wintypes.HWND,
      ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)
_bind(u32, "GetAncestor", wintypes.HWND, wintypes.HWND, wintypes.UINT)
_bind(u32, "GetWindow", wintypes.HWND, wintypes.HWND, wintypes.UINT)
_bind(u32, "WindowFromPoint", wintypes.HWND, wintypes.POINT)
_bind(u32, "GetCursorPos", wintypes.BOOL, ctypes.POINTER(wintypes.POINT))
_bind(u32, "SetCursorPos", wintypes.BOOL, ctypes.c_int, ctypes.c_int)
_bind(u32, "GetClipboardSequenceNumber", wintypes.DWORD)
_bind(u32, "SendInput", wintypes.UINT, wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_bind(u32, "VkKeyScanW", ctypes.c_short, wintypes.WCHAR)
_bind(u32, "GetSystemMetrics", ctypes.c_int, ctypes.c_int)
_bind(u32, "GetWindowDC", wintypes.HDC, wintypes.HWND)
_bind(u32, "ReleaseDC", ctypes.c_int, wintypes.HWND, wintypes.HDC)
_bind(u32, "PrintWindow", wintypes.BOOL, wintypes.HWND, wintypes.HDC, wintypes.UINT)
_bind(g32, "CreateCompatibleDC", wintypes.HDC, wintypes.HDC)
_bind(g32, "CreateCompatibleBitmap", wintypes.HBITMAP, wintypes.HDC, ctypes.c_int, ctypes.c_int)
_bind(g32, "SelectObject", wintypes.HGDIOBJ, wintypes.HDC, wintypes.HGDIOBJ)
_bind(g32, "DeleteObject", wintypes.BOOL, wintypes.HGDIOBJ)
_bind(g32, "DeleteDC", wintypes.BOOL, wintypes.HDC)
_bind(g32, "GetDIBits", ctypes.c_int, wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
      ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wintypes.UINT)
_bind(k32, "GetCurrentThreadId", wintypes.DWORD)
_bind(dwmapi, "DwmGetWindowAttribute", ctypes.c_long, wintypes.HWND, wintypes.DWORD,
      ctypes.c_void_p, wintypes.DWORD)

# Must run before any window geometry call: otherwise rects/cursor coords are
# DPI-virtualized on scaled displays and captures/clicks become misaligned.
# -4 == DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 (Win10 1703+); fallback for older builds.
# Failure here usually means awareness was already set by the host process, which is fine.
if hasattr(u32, "SetProcessDpiAwarenessContext"):
    _bind(u32, "SetProcessDpiAwarenessContext", wintypes.BOOL, ctypes.c_void_p)
    if not u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
        u32.SetProcessDPIAware()
else:
    u32.SetProcessDPIAware()

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SW_RESTORE = 9
SW_MAXIMIZE = 3

PW_RENDERFULLCONTENT = 2
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14

GA_ROOT = 2
GW_OWNER = 4
UOI_NAME = 2
DESKTOP_ALL_ACCESS = 0x01FF
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_PRIOR = 0x21  # Page Up
VK_NEXT = 0x22   # Page Down
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_INSERT = 0x2D
VK_DELETE = 0x2E
VK_LWIN = 0x5B
VK_APPS = 0x5D
VK_F1 = 0x70

KEY_MAP = {
    "enter": VK_RETURN, "return": VK_RETURN,
    "esc": VK_ESCAPE, "escape": VK_ESCAPE,
    "tab": VK_TAB,
    "space": VK_SPACE,
    "backspace": VK_BACK,
    "delete": VK_DELETE, "del": VK_DELETE,
    "insert": VK_INSERT, "ins": VK_INSERT,
    "home": VK_HOME, "end": VK_END,
    "pagedown": VK_NEXT, "pgdn": VK_NEXT,
    "pageup": VK_PRIOR, "pgup": VK_PRIOR,
    "up": VK_UP, "down": VK_DOWN, "left": VK_LEFT, "right": VK_RIGHT,
    "ctrl": VK_CONTROL, "control": VK_CONTROL,
    "alt": VK_MENU,
    "shift": VK_SHIFT,
    "win": VK_LWIN,
    "apps": VK_APPS, "menu": VK_APPS,
    **{f"f{i}": VK_F1 + i - 1 for i in range(1, 25)},
}

# Keys that live on the extended (non-numpad) cluster; without the flag some apps
# interpret them as numpad keys when NumLock is off.
EXTENDED_VKS = frozenset({
    VK_PRIOR, VK_NEXT, VK_END, VK_HOME, VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN,
    VK_INSERT, VK_DELETE, VK_LWIN, VK_APPS,
})

# Clipboard formats that hold plain text only (CF_TEXT, CF_OEMTEXT, CF_UNICODETEXT, CF_LOCALE).
CF_UNICODETEXT = 13
PLAIN_TEXT_FORMATS = frozenset({1, 7, 13, 16})

UNICODE_SETTLE_S = 0.05     # let the target process each character before checking focus again
FOREGROUND_TIMEOUT_S = 1.0
PASTE_SETTLE_S = 0.8        # time the target app gets to read the clipboard before restore


class WindowNotFoundError(LookupError):
    """No window matches the selector."""


class AmbiguousWindowError(LookupError):
    """More than one window matches the selector; the caller must narrow it (e.g. --hwnd)."""


# ---------------------------------------------------------------------------
# Desktop binding
# ---------------------------------------------------------------------------
_bound_threads: dict[int, str] = {}


def _desktop_name(h_desk) -> str:
    buf = ctypes.create_unicode_buffer(256)
    needed = wintypes.DWORD(0)
    if not u32.GetUserObjectInformationW(h_desk, UOI_NAME, buf, ctypes.sizeof(buf), ctypes.byref(needed)):
        raise ctypes.WinError(ctypes.get_last_error())
    return buf.value


def ensure_desktop() -> str:
    """Bind the calling thread to the interactive input desktop and return its name.

    Agent runners may start inside an isolated desktop where EnumWindows sees nothing
    and injected input goes nowhere. Raises RuntimeError when the input desktop is
    unreachable instead of letting every later call silently operate on an empty desktop.
    """
    tid = k32.GetCurrentThreadId()
    if tid in _bound_threads:
        return _bound_threads[tid]

    h_input = u32.OpenInputDesktop(0, False, DESKTOP_ALL_ACCESS)
    if not h_input:
        err = ctypes.get_last_error()
        raise RuntimeError(
            f"OpenInputDesktop failed (error {err}): no interactive desktop is reachable. "
            "The workstation may be locked, a UAC prompt may own the secure desktop, "
            "or this process runs in a non-interactive session."
        )

    keep_handle = False
    try:
        input_name = _desktop_name(h_input)
        current = u32.GetThreadDesktop(tid)
        current_name = _desktop_name(current) if current else "<none>"
        if current_name != input_name:
            if not u32.SetThreadDesktop(h_input):
                err = ctypes.get_last_error()
                raise RuntimeError(
                    f"SetThreadDesktop('{input_name}') failed (error {err}); thread is on '{current_name}'. "
                    "The thread already owns windows or hooks; call ensure_desktop() before creating UI on it."
                )
            # The thread now uses this handle; it must stay open for the thread's lifetime.
            keep_handle = True
    finally:
        if not keep_handle:
            u32.CloseDesktop(h_input)

    _bound_threads[tid] = input_name
    return input_name


# ---------------------------------------------------------------------------
# Window discovery
# ---------------------------------------------------------------------------
def get_window_rect(hwnd) -> tuple[int, int, int, int]:
    """Visible frame (DWM extended bounds) in physical screen pixels."""
    rect = wintypes.RECT()
    hr = dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect))
    if hr != 0 and not u32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise RuntimeError(f"Cannot read geometry of HWND {hwnd} (DWM hr={hr:#x}, error {ctypes.get_last_error()})")
    return rect.left, rect.top, rect.right, rect.bottom


def _window_text(hwnd) -> str:
    length = u32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    u32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def _is_cloaked(hwnd) -> bool:
    # Cloaked windows (suspended UWP frames, other virtual desktops) report visible but are not drawn.
    cloaked = wintypes.DWORD(0)
    hr = dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return hr == 0 and cloaked.value != 0


def _process_name(pid: int) -> str:
    try:
        return psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        # Expected for elevated/protected or just-exited processes; the name is informational only.
        return "unknown"


def _process_identity(pid: int) -> dict:
    result = {"proc": "unknown", "exe_path": None, "create_time": None, "identity_errors": []}
    try:
        process = psutil.Process(pid)
        with process.oneshot():
            for key, attribute in (("proc", "name"), ("exe_path", "exe"), ("create_time", "create_time")):
                try:
                    result[key] = getattr(process, attribute)() or result[key]
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess) as exc:
                    result["identity_errors"].append(f"{attribute}: {type(exc).__name__}")
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess) as exc:
        result["identity_errors"].append(type(exc).__name__)
    return result


def same_executable(left: str | None, right: str | None) -> bool:
    """Compare filesystem identity, including case, short-path and symlink aliases."""
    if not left or not right:
        return False
    try:
        return os.path.samefile(left, right)
    except (OSError, ValueError):
        return False


def assert_window_identity(window: dict, *, pid=None, exe_path=None, create_time=None) -> None:
    if pid is not None and window["pid"] != pid:
        raise RuntimeError("Window identity changed: PID mismatch; refresh the target")
    if exe_path is not None and not same_executable(window.get("exe_path"), exe_path):
        raise RuntimeError("Window identity changed or unavailable: executable mismatch; refresh the target")
    if create_time is not None:
        actual = window.get("create_time")
        if not math.isfinite(create_time) or actual is None or abs(actual - create_time) > 0.001:
            raise RuntimeError("Window identity changed or unavailable: process instance mismatch; refresh the target")


def _window_info(hwnd) -> dict:
    cls_buf = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(hwnd, cls_buf, 256)
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    l, t, r, b = get_window_rect(hwnd)
    identity = _process_identity(pid.value)
    return {
        "hwnd": hwnd,
        "title": _window_text(hwnd),
        "class": cls_buf.value,
        **identity,
        "pid": pid.value,
        "owner_hwnd": u32.GetWindow(hwnd, GW_OWNER) or None,
        "rect": [l, t, r, b],
        "size": [r - l, b - t],
        "minimized": bool(u32.IsIconic(hwnd)),
        "cloaked": _is_cloaked(hwnd),
    }


def _describe(hwnd) -> str:
    if not hwnd:
        return "<no window>"
    return f"HWND {hwnd} ('{_window_text(hwnd)}')"


def list_windows(include_cloaked: bool = False) -> list[dict]:
    """Visible, titled top-level windows. Minimized windows are included; cloaked ones only on request."""
    ensure_desktop()
    windows: list[dict] = []
    errors: list[BaseException] = []

    def enum_cb(hwnd, _):
        try:
            if not u32.IsWindowVisible(hwnd):
                return True
            try:
                info = _window_info(hwnd)
            except (RuntimeError, OSError):
                # Transient window (tooltip, menu, destroyed mid-enumeration) whose geometry or
                # properties cannot be read. Skip it and continue enumeration.
                return True
            if not info["title"]:
                return True
            # Minimized windows shrink to a ~160x28 stub, so the size filter would hide them.
            if not info["minimized"] and (info["size"][0] <= 80 or info["size"][1] <= 80):
                return True
            if info["cloaked"] and not include_cloaked:
                return True
            windows.append(info)
            return True  # a falsy return aborts EnumWindows
        except BaseException as exc:  # ctypes would print and drop it; re-raised after enumeration
            errors.append(exc)
            return False

    cb = WNDENUMPROC(enum_cb)
    ok = u32.EnumWindows(cb, 0)
    if errors:
        raise errors[0]
    if not ok:
        err = ctypes.get_last_error()
        if err != 0:
            raise ctypes.WinError(err)
    return windows


def find_windows(hwnd=None, title=None, proc=None, include_cloaked=False) -> list[dict]:
    """All windows matching every given selector (title/proc are case-insensitive substrings)."""
    if hwnd is not None:
        ensure_desktop()
        try:
            candidates = [_window_info(hwnd)] if u32.IsWindow(hwnd) else []
        except (RuntimeError, OSError):
            candidates = []
    else:
        candidates = list_windows(include_cloaked=include_cloaked)
    if not include_cloaked:
        candidates = [w for w in candidates if not w["cloaked"]]
    if title:
        needle = title.lower()
        candidates = [w for w in candidates if needle in w["title"].lower()]
    if proc:
        needle = proc.lower()
        candidates = [w for w in candidates if needle in w["proc"].lower()]
    return candidates


def find_window(hwnd=None, title=None, proc=None) -> dict | None:
    """The single window matching the selector, None if nothing matches.

    Raises AmbiguousWindowError on multiple matches instead of guessing, because acting on
    the wrong window (typing, clicking) is worse than stopping.
    """
    if hwnd is None and not title and not proc:
        raise ValueError("A window selector is required: hwnd, title, or proc")
    matches = find_windows(hwnd=hwnd, title=title, proc=proc)
    if len(matches) > 1:
        listing = "; ".join(f"[{w['hwnd']}] {w['proc']} '{w['title']}'" for w in matches)
        raise AmbiguousWindowError(f"{len(matches)} windows match; re-run with --hwnd: {listing}")
    return matches[0] if matches else None


def require_window(hwnd=None, title=None, proc=None) -> dict:
    target = find_window(hwnd=hwnd, title=title, proc=proc)
    if target is None:
        selector = ", ".join(f"{k}={v!r}" for k, v in (("hwnd", hwnd), ("title", title), ("proc", proc)) if v)
        raise WindowNotFoundError(f"No visible window matches {selector}. Run 'list' (or 'list --all') to inspect.")
    return target


def _require_usable(hwnd) -> None:
    if not u32.IsWindow(hwnd):
        raise RuntimeError(f"HWND {hwnd} is not a valid window")
    if u32.IsIconic(hwnd):
        raise RuntimeError(f"{_describe(hwnd)} is minimized; run 'activate' first")


def _is_within(hwnd_hit, hwnd_target, allow_owned: bool = True) -> bool:
    """True if hwnd_hit is the target, a child of it, or a popup/dialog owned by it."""
    h = u32.GetAncestor(hwnd_hit, GA_ROOT) if hwnd_hit else None
    while h:
        if h == hwnd_target:
            return True
        if not allow_owned:
            return False
        h = u32.GetWindow(h, GW_OWNER)
    return False


def _assert_point_on(hwnd, x: int, y: int) -> None:
    hit = u32.WindowFromPoint(wintypes.POINT(x, y))
    if not _is_within(hit, hwnd, allow_owned=False):
        owned_note = ""
        if _is_within(hit, hwnd, allow_owned=True):
            owned_note = f" (NOTE: {_describe(hit)} is an owned popup/dialog of this window; dismiss or interact with it directly)."
        raise RuntimeError(
            f"Screen point ({x}, {y}) is covered by {_describe(hit)}, not the target {_describe(hwnd)}.{owned_note} "
            "Run 'activate' on the target first."
        )


def _assert_foreground(hwnd) -> None:
    _require_usable(hwnd)
    info = GUITHREADINFO()
    info.cbSize = ctypes.sizeof(info)
    if not u32.GetGUIThreadInfo(0, ctypes.byref(info)):
        raise RuntimeError(f"Cannot verify keyboard focus (error {ctypes.get_last_error()})")
    if (not _is_within(_foreground(), hwnd, allow_owned=False)
            or not info.hwndFocus or not _is_within(info.hwndFocus, hwnd, allow_owned=False)):
        fg = _foreground()
        owned_note = ""
        if _is_within(fg, hwnd, allow_owned=True):
            owned_note = f" (NOTE: {_describe(fg)} is an owned popup/dialog of the target window)."
        raise RuntimeError(
            f"Keyboard focus changed from {_describe(hwnd)} to {_describe(fg)};{owned_note} "
            "input stopped. Observe the current window and explicitly target any dialog before retrying."
        )


# ---------------------------------------------------------------------------
# Input primitives
# ---------------------------------------------------------------------------
def _key_input(vk: int = 0, up: bool = False, scan: int = 0, flags: int = 0) -> INPUT:
    if vk in EXTENDED_VKS:
        flags |= KEYEVENTF_EXTENDEDKEY
    if up:
        flags |= KEYEVENTF_KEYUP
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return inp


def _mouse_input(flags: int, data: int = 0, dx: int = 0, dy: int = 0) -> INPUT:
    inp = INPUT(type=INPUT_MOUSE)
    inp.mi = MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
    return inp


def _send_inputs(inputs: list[INPUT]) -> None:
    if not inputs:
        return
    arr = (INPUT * len(inputs))(*inputs)
    sent = u32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    if sent != len(inputs):
        raise RuntimeError(
            f"SendInput injected {sent}/{len(inputs)} events (error {ctypes.get_last_error()}). "
            "Input is blocked by a secure desktop or another input-blocking process."
        )


def _foreground() -> int | None:
    return u32.GetForegroundWindow()


# ---------------------------------------------------------------------------
# Window actions
# ---------------------------------------------------------------------------
def _request_foreground(hwnd, use_alt: bool) -> None:
    cur_thread = k32.GetCurrentThreadId()
    fg = _foreground()
    fg_thread = u32.GetWindowThreadProcessId(fg, None) if fg else 0
    # Sharing input state with the current foreground thread lifts the foreground lock.
    attached = bool(fg_thread and fg_thread != cur_thread and u32.AttachThreadInput(cur_thread, fg_thread, True))
    try:
        if use_alt:
            # Fallback: a synthetic Alt tap. Can toggle the menu bar in the previous app, so it is not tried first.
            try:
                _send_inputs([_key_input(VK_MENU)])
            finally:
                _send_inputs([_key_input(VK_MENU, up=True)])
        # Do not inject MOVE here: even a zero-distance event triggers application handlers.
        u32.SetForegroundWindow(hwnd)
        u32.BringWindowToTop(hwnd)
    finally:
        if attached:
            u32.AttachThreadInput(cur_thread, fg_thread, False)


def _wait_foreground(hwnd, timeout: float, *, allow_owned: bool = False) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        if _is_within(_foreground(), hwnd, allow_owned=allow_owned):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


def activate_window(hwnd, maximize: bool = False, *, allow_owned: bool = False) -> None:
    """Bring hwnd to the foreground and verify it actually got there; raises otherwise."""
    ensure_desktop()
    if not u32.IsWindow(hwnd):
        raise RuntimeError(f"HWND {hwnd} is not a valid window")
    # Only restore when minimized: SW_RESTORE on a maximized window would un-maximize it.
    if u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, SW_RESTORE)
    if maximize:
        u32.ShowWindow(hwnd, SW_MAXIMIZE)
    if _is_within(_foreground(), hwnd, allow_owned=allow_owned):
        return
    for use_alt in (False, True):
        _request_foreground(hwnd, use_alt)
        if _wait_foreground(hwnd, FOREGROUND_TIMEOUT_S / 2, allow_owned=allow_owned):
            return
    fg = _foreground()
    owned_note = ""
    if not allow_owned and _is_within(fg, hwnd, allow_owned=True):
        owned_note = f" (NOTE: {_describe(fg)} is an owned popup/dialog of this window; dismiss or target it directly)."
    raise RuntimeError(
        f"Windows refused to bring {_describe(hwnd)} to the foreground; current foreground is "
        f"{_describe(fg)}.{owned_note} Ask the user to click the target window once, then retry."
    )


def resize_window(hwnd, x, y, width, height):
    """Move/resize so the *visible* (DWM) frame lands at (x, y) with size width x height.

    SetWindowPos works on the raw rect, which includes invisible resize borders,
    so the raw-vs-visible delta is measured and compensated. Returns the actual
    visible rect; apps may clamp to their own minimum size, so callers must
    compare it with the request instead of assuming success.
    """
    ensure_desktop()
    if not u32.IsWindow(hwnd):
        raise RuntimeError(f"HWND {hwnd} is not a valid window")
    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid size {width}x{height}")
    # A maximized/minimized window ignores or overrides SetWindowPos geometry.
    if u32.IsZoomed(hwnd) or u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.3)

    raw = wintypes.RECT()
    if not u32.GetWindowRect(hwnd, ctypes.byref(raw)):
        raise ctypes.WinError(ctypes.get_last_error())
    vl, vt, vr, vb = get_window_rect(hwnd)
    pad_l, pad_t = vl - raw.left, vt - raw.top
    pad_r, pad_b = raw.right - vr, raw.bottom - vb

    ok = u32.SetWindowPos(
        hwnd, None,
        x - pad_l, y - pad_t,
        width + pad_l + pad_r, height + pad_t + pad_b,
        SWP_NOZORDER | SWP_NOACTIVATE,
    )
    if not ok:
        raise RuntimeError(f"SetWindowPos failed for HWND {hwnd} (error {ctypes.get_last_error()})")
    time.sleep(0.3)  # let the app process WM_SIZE and repaint
    return get_window_rect(hwnd)


# ---------------------------------------------------------------------------
# Capture
# ---------------------------------------------------------------------------
def capture_window_isolated(hwnd, out_path, timeout=5.0):
    """Bound PrintWindow's synchronous application call in an owned child process."""
    if not math.isfinite(timeout) or not 0 < timeout <= 60:
        raise ValueError("Screenshot timeout must be finite and between 0 and 60 seconds")
    ensure_desktop()
    _require_usable(hwnd)
    destination = Path(out_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f"{destination.stem}.{uuid.uuid4().hex}.capture.png")
    try:
        try:
            result = subprocess.run([sys.executable, str(Path(__file__).with_name("computer_use.py").resolve()), "--capture-worker",
                                     str(hwnd), str(temporary)], capture_output=True, text=True,
                                    encoding="utf-8", timeout=timeout,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"Window screenshot timed out after {timeout}s; target may be unresponsive. "
                               "Observe the window before retrying or use screenshot --full.") from exc
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or f"Screenshot worker exited with code {result.returncode}")
        temporary.replace(destination)
        return True
    finally:
        temporary.unlink(missing_ok=True)


def _capture_window_direct(hwnd, out_path):
    """Capture only the target window's visible frame via PrintWindow.

    PrintWindow paints relative to the raw window origin (GetWindowRect), which
    includes the invisible resize border (~8px on Win10/11, and negative coords
    when maximized). The bitmap is therefore sized by GetWindowRect and then
    cropped to the DWM visible frame. Pixel (0, 0) of the result equals
    `click --relative --x 0 --y 0` on the same window.
    """
    ensure_desktop()
    _require_usable(hwnd)

    raw = wintypes.RECT()
    if not u32.GetWindowRect(hwnd, ctypes.byref(raw)):
        raise RuntimeError(f"GetWindowRect failed for HWND {hwnd}")
    raw_w = raw.right - raw.left
    raw_h = raw.bottom - raw.top
    if raw_w <= 0 or raw_h <= 0:
        raise RuntimeError(f"HWND {hwnd} has empty geometry {raw_w}x{raw_h}")

    vis_l, vis_t, vis_r, vis_b = get_window_rect(hwnd)
    # Visible frame expressed in raw-window coordinates, clamped to the bitmap.
    crop = (
        max(0, vis_l - raw.left),
        max(0, vis_t - raw.top),
        min(raw_w, vis_r - raw.left),
        min(raw_h, vis_b - raw.top),
    )
    if crop[2] <= crop[0] or crop[3] <= crop[1]:
        raise RuntimeError(f"HWND {hwnd} has non-positive visible frame crop {crop}")

    hwnd_dc = u32.GetWindowDC(hwnd)
    if not hwnd_dc:
        raise RuntimeError(f"GetWindowDC failed for HWND {hwnd}")
    mem_dc = None
    bitmap = None
    old_bmp = None
    try:
        mem_dc = g32.CreateCompatibleDC(hwnd_dc)
        if not mem_dc:
            raise RuntimeError("Cannot allocate GDI device context for capture")
        bitmap = g32.CreateCompatibleBitmap(hwnd_dc, raw_w, raw_h)
        if not bitmap:
            raise RuntimeError("Cannot allocate GDI bitmap for capture")
        old_bmp = g32.SelectObject(mem_dc, bitmap)
        if not old_bmp or old_bmp in (-1, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
            raise RuntimeError("SelectObject failed for capture")

        if not u32.PrintWindow(hwnd, mem_dc, PW_RENDERFULLCONTENT):
            raise RuntimeError(f"PrintWindow failed for HWND {hwnd}")

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = raw_w
        bmi.bmiHeader.biHeight = -raw_h  # top-down rows
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB

        buf = ctypes.create_string_buffer(raw_w * raw_h * 4)
        restored = g32.SelectObject(mem_dc, old_bmp)
        if not restored or restored in (-1, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
            raise RuntimeError("Cannot deselect capture bitmap before GetDIBits")
        old_bmp = None
        copied = g32.GetDIBits(mem_dc, bitmap, 0, raw_h, buf, ctypes.byref(bmi), 0)
        if copied != raw_h:
            raise RuntimeError(f"GetDIBits copied {copied}/{raw_h} rows")
    finally:
        if mem_dc:
            if old_bmp and old_bmp not in (-1, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
                g32.SelectObject(mem_dc, old_bmp)
            g32.DeleteDC(mem_dc)
        if bitmap:
            g32.DeleteObject(bitmap)
        u32.ReleaseDC(hwnd, hwnd_dc)

    img = Image.frombuffer("RGBA", (raw_w, raw_h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    img = img.crop(crop)

    # Some GPU-composited apps return an all-black surface; surface that instead of saving garbage.
    if img.getextrema() == ((0, 0), (0, 0), (0, 0)):
        raise RuntimeError(
            f"PrintWindow returned a blank surface for HWND {hwnd}; "
            "use 'screenshot --full' with the window activated as a fallback"
        )

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path)
    return True


def capture_screen(out_path) -> tuple[int, int]:
    """Capture every monitor. Returns the virtual-screen origin: screen = image pixel + origin."""
    ensure_desktop()
    from PIL import ImageGrab
    img = ImageGrab.grab(all_screens=True)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    img.save(out_path)
    return u32.GetSystemMetrics(SM_XVIRTUALSCREEN), u32.GetSystemMetrics(SM_YVIRTUALSCREEN)
