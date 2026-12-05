"""Public Python facade and CLI for native Windows computer use.

Exit codes: 0 success, 1 operational failure, 2 command usage error.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from ctypes import wintypes

from windows_backend import (
    AmbiguousWindowError,
    GA_ROOT,
    WindowNotFoundError,
    _capture_window_direct,
    _describe,
    _foreground,
    _require_usable,
    _window_info,
    activate_window,
    assert_window_identity,
    capture_screen,
    capture_window_isolated,
    ensure_desktop,
    find_window,
    find_windows,
    get_window_rect,
    list_windows,
    require_window,
    resize_window,
    u32,
)

from input_actions import (
    click_coords,
    drag_coords,
    move_coords,
    scroll_viewport,
    send_hotkey,
    type_text,
)

import uuid
from pathlib import Path
import frame_tracker
from target_session import CalibrationRequired, TargetChangedError, TargetIdentity, TargetSession
from workflow import (
    Observation, Outcome, Step, StepFailed, StepResult, UncertainOutcomeError,
    WaitTimeout, WorkflowCancelled, WorkflowRunner, WorkflowTimeout, wait_until,
)

__all__ = [
    "ensure_desktop", "list_windows", "find_windows", "find_window", "require_window",
    "get_window_rect", "activate_window", "resize_window",
    "capture_window_isolated", "capture_screen",
    "move_coords", "click_coords", "drag_coords", "scroll_viewport", "send_hotkey", "type_text",
    "WindowNotFoundError", "AmbiguousWindowError",
    "find_apps", "launch_app",
    "TargetSession", "TargetIdentity", "TargetChangedError", "CalibrationRequired",
    "Observation", "Outcome", "Step", "StepResult", "StepFailed", "UncertainOutcomeError",
    "WorkflowRunner", "WorkflowCancelled", "WorkflowTimeout", "WaitTimeout", "wait_until",
]


def find_apps(name: str, **kwargs) -> dict:
    from app_discovery import find_apps as discover
    return discover(name, **kwargs)


def launch_app(**kwargs) -> dict:
    from app_launcher import launch_app as launch
    return launch(**kwargs)


def _add_selector(p: argparse.ArgumentParser) -> None:
    p.add_argument("--hwnd", type=int, help="Window HWND")
    p.add_argument("--title", type=str, help="Window title substring (case-insensitive)")
    p.add_argument("--proc", type=str, help="Process name substring (case-insensitive)")
    p.add_argument("--expect-pid", type=int, help="Reject a window owned by a different PID")
    p.add_argument("--expect-exe", help="Reject a window with a different/unreadable executable")
    p.add_argument("--expect-created", type=float, help="Expected process creation time (guards PID reuse)")


def _has_selector(args) -> bool:
    return args.hwnd is not None or bool(args.title) or bool(args.proc)


def _resolve(args) -> dict:
    target = require_window(hwnd=args.hwnd, title=args.title, proc=args.proc)
    _validate_target(args, target)
    return target


def _validate_target(args, target: dict) -> None:
    assert_window_identity(target, pid=getattr(args, "expect_pid", None),
                           exe_path=getattr(args, "expect_exe", None),
                           create_time=getattr(args, "expect_created", None))


def _has_guard(args) -> bool:
    return any(getattr(args, field, None) is not None
               for field in ("expect_pid", "expect_exe", "expect_created"))



def _add_action_extensions(parser_obj, preview: bool = False) -> None:
    parser_obj.add_argument("--frame", type=str, help="Observed screenshot path to bind coordinates and geometry against")
    parser_obj.add_argument("--after-screenshot", type=str, help="Capture post-action screenshot (preserved even on error)")
    parser_obj.add_argument("--json", action="store_true", help="Output action result as JSON")
    if preview:
        parser_obj.add_argument("--preview", type=str, help="Save annotated preview showing target on frame")

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Windows Computer Use Automation CLI")
    parser.add_argument("--record-session", help="Attach this operation's timing to an active recording session")
    parser.add_argument("--video-out", help="Record and finalize one targeted action in this CLI process (.webm)")
    parser.add_argument("--video-duration", type=float, default=30.0, help="Maximum video seconds")
    parser.add_argument("--video-fps", type=int, default=24)
    parser.add_argument("--video-crf", type=int, default=28)
    parser.add_argument("--video-tail", type=float, default=0.5, help="Post-action capture seconds")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("apps", help="Read local installed-app launch specifications, without screenshots")
    app_actions = p.add_subparsers(dest="apps_command", required=True)
    find = app_actions.add_parser("find", help="Find exact names plus non-launchable suggestions")
    find.add_argument("--name", required=True)
    find.add_argument("--json", action="store_true")

    p = sub.add_parser("launch", help="Resolve/attach/launch a verified local Win32 app")
    choice = p.add_mutually_exclusive_group(required=True)
    choice.add_argument("--name", help="Exact application name")
    choice.add_argument("--exe", help="Explicit executable path")
    p.add_argument("--wait-window", action="store_true", help="Wait for verified window identity; timeout is a failure")
    p.add_argument("--timeout", type=float, default=15.0)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("list", help="List visible top-level windows")
    p.add_argument("--json", action="store_true", help="Output as JSON")
    p.add_argument("--all", action="store_true", help="Include cloaked windows (suspended UWP, other virtual desktops)")

    p = sub.add_parser("activate", help="Bring a window to the foreground (verified)")
    _add_selector(p)
    p.add_argument("--maximize", action="store_true", help="Maximize the window")

    p = sub.add_parser("screenshot", help="Capture an isolated window or all monitors")
    _add_selector(p)
    p.add_argument("--full", action="store_true", help="Capture all monitors instead of one window")
    p.add_argument("--out", type=str, required=True, help="Output PNG path")
    p.add_argument("--timeout", type=float, default=5.0, help="Isolated capture timeout in seconds")
    p.add_argument("--json", action="store_true", help="Output capture result as JSON")

    p = sub.add_parser("scroll", help="Scroll without clicking")
    _add_selector(p)
    p.add_argument("--direction", choices=["down", "up"], default="down")
    p.add_argument("--steps", type=int, default=5, help="Number of scroll steps")
    p.add_argument("--delta", type=int, default=600, help="Wheel delta per step (120 = one notch)")
    p.add_argument("--delay", type=float, default=1.2, help="Seconds between steps")
    p.add_argument("--mode", choices=["wheel", "keys"], default="wheel", help="Wheel events or Page Down/Up")
    p.add_argument("--x", type=int, help="Window-relative hover X for wheel mode (default: center)")
    p.add_argument("--y", type=int, help="Window-relative hover Y for wheel mode (default: center)")
    _add_action_extensions(p)

    p = sub.add_parser("move", help="Move cursor without clicking (hover)")
    _add_selector(p)
    p.add_argument("--x", type=int, required=True)
    p.add_argument("--y", type=int, required=True)
    p.add_argument("--relative", action="store_true",
                   help="Coordinates are relative to the target's visible frame")
    p.add_argument("--steps", type=int, default=1, help="Number of intermediate interpolation steps")
    _add_action_extensions(p)

    p = sub.add_parser("click", help="Click a point (hardware-level pointer injection)")
    _add_selector(p)
    p.add_argument("--x", type=int, required=True)
    p.add_argument("--y", type=int, required=True)
    p.add_argument("--relative", action="store_true",
                   help="Coordinates are relative to the target's visible frame (same as its isolated screenshot)")
    p.add_argument("--button", choices=["left", "right", "middle"], default="left",
                   help="Mouse button to click (default: left)")
    p.add_argument("--double", action="store_true", help="Perform a double-click")
    p.add_argument("--hold", type=float, default=0.05,
                   help="Duration to hold button down in seconds (default: 0.05)")
    _add_action_extensions(p, preview=True)

    p = sub.add_parser("click-box", help="Click the center of a screenshot-relative rectangle")
    _add_selector(p)
    p.add_argument("--box", type=int, nargs=4, required=True, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                   help="Visible control bounds in the isolated screenshot; right/bottom are exclusive")
    p.add_argument("--button", choices=["left", "right", "middle"], default="left")
    p.add_argument("--hold", type=float, default=0.05)
    _add_action_extensions(p, preview=True)

    p = sub.add_parser("targets", help="Discover semantic UI Automation controls for a window")
    _add_selector(p)
    p.add_argument("--query", help="Target name or text substring/regex")
    p.add_argument("--exact", action="store_true", help="Match target name exactly")
    p.add_argument("--type", dest="control_type", help="UIA ControlType name (Button, Edit, TabItem, Hyperlink, ComboBox, etc.)")
    p.add_argument("--frame", help="Path to verified screenshot to bind target bounds against")
    p.add_argument("--offscreen", action="store_true", help="Include offscreen controls")
    p.add_argument("--max", type=int, default=50, help="Maximum number of candidates to return")
    p.add_argument("--json", action="store_true", help="Output results as JSON")

    p = sub.add_parser("click-target", help="Click a discovered semantic target by ID")
    _add_selector(p)
    p.add_argument("--target-id", required=True, help="Candidate target ID returned by 'targets' (e.g. target-1)")
    p.add_argument("--button", choices=["left", "right", "middle"], default="left")
    p.add_argument("--hold", type=float, default=0.05)
    _add_action_extensions(p, preview=True)

    p = sub.add_parser("drag", help="Drag from (x1, y1) to (x2, y2)")
    _add_selector(p)
    p.add_argument("--x1", type=int, required=True, help="Start X")
    p.add_argument("--y1", type=int, required=True, help="Start Y")
    p.add_argument("--x2", type=int, required=True, help="End X")
    p.add_argument("--y2", type=int, required=True, help="End Y")
    p.add_argument("--relative", action="store_true",
                   help="Coordinates are relative to the target's visible frame")
    p.add_argument("--steps", type=int, default=15, help="Number of intermediate interpolation steps")
    p.add_argument("--duration", type=float, default=0.3, help="Duration of drag in seconds")
    p.add_argument("--button", choices=["left", "right", "middle"], default="left",
                   help="Mouse button to drag with (default: left)")
    p.add_argument("--hold", type=float, default=0.0,
                   help="Seconds to hold button at destination before releasing (default: 0.0)")
    _add_action_extensions(p)

    p = sub.add_parser("hotkey", help="Send a key combination")
    _add_selector(p)
    p.add_argument("--keys", type=str, required=True, help="e.g. 'ctrl+t', 'enter', 'escape', 'f5'")
    _add_action_extensions(p)

    p = sub.add_parser("type", help="Type text into the focused control")
    _add_selector(p)
    p.add_argument("--text", type=str, required=True)
    p.add_argument("--method", choices=["unicode", "paste"], default="unicode")
    p.add_argument("--clobber-clipboard", action="store_true",
                   help="Paste mode: allow discarding non-text clipboard content")
    _add_action_extensions(p)

    p = sub.add_parser("resize", help="Move/resize window (visible-frame coordinates)")
    _add_selector(p)
    p.add_argument("--x", type=int, required=True)
    p.add_argument("--y", type=int, required=True)
    p.add_argument("--width", type=int, required=True)
    p.add_argument("--height", type=int, required=True)
    p = sub.add_parser("record", help="Record a target window as VP9/WebM on a detached worker")
    actions = p.add_subparsers(dest="record_command", required=True)
    start = actions.add_parser("start", help="Start recording and wait until capture and encoder are ready")
    _add_selector(start)
    start.add_argument("--out", required=True)
    start.add_argument("--fps", type=int, default=24)
    start.add_argument("--crf", type=int, default=28)
    start.add_argument("--duration", type=float, default=30.0, help="Maximum recording seconds (up to 600)")
    start.add_argument("--ready-timeout", type=float, default=10.0)
    start.add_argument("--ffmpeg", help="FFmpeg executable path")
    start.add_argument("--threads", type=int, default=2)
    start.add_argument("--resize-policy", choices=["fit", "stop"], default="fit")
    for name in ("status", "stop", "mark"):
        action = actions.add_parser(name)
        action.add_argument("--session", required=True, help="Absolute .recording.json path returned by start")
        if name == "stop":
            action.add_argument("--timeout", type=float, default=15.0)
        if name == "mark":
            action.add_argument("--label", required=True)
    return parser


def _dispatch_apps(args) -> int:
    from app_discovery import public_discovery
    from app_launcher import AppLaunchError
    try:
        result = public_discovery(find_apps(args.name)) if args.command == "apps" else \
                 launch_app(name=args.name, exe=args.exe, wait_window=args.wait_window, timeout=args.timeout)
    except AppLaunchError as exc:
        if args.json:
            print(json.dumps(exc.result, ensure_ascii=False, indent=2))
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Status: {result['status']}")
        if args.command == "apps":
            for candidate in result["candidates"]:
                print(f"{candidate['display_name']}: {candidate['exe_path']} [{candidate['validation']}]")
        elif window := result.get("window"):
            print(f"Verified HWND {window['hwnd']}, PID {window['pid']}, executable {window['exe_path']}")
            print("Inspect a target-window screenshot before claiming visual readiness.")
    return 0



def _validate_and_bind_frame(args, target):
    if not target or "hwnd" not in target:
        return None
    frame_path = getattr(args, "frame", None)
    if frame_path:
        frame = frame_tracker.load_frame_metadata(frame_path)
        if frame is None:
            raise ValueError(f"Specified frame image does not exist, has mismatched bytes, or is unreadable: {frame_path}")
        frame_tracker.validate_frame_alignment(target, frame)
        return frame
    else:
        active = frame_tracker.get_active_frame(target["hwnd"])
        if active is None:
            raise RuntimeError(
                f"No active observation/screenshot exists for HWND {target.get('hwnd')}. "
                "Capture a screenshot first or specify --frame."
            )
        frame_tracker.validate_frame_alignment(target, active)
        return active


_ACTION_STATE: dict = {
    "input_delivery": "REJECTED",
    "ui_outcome": "NOT_APPLIED",
    "after_screenshot": None,
    "after_screenshot_skipped": None,
}
_OWNED_VIDEO_JSON: bool = False
_JSON_BUFFER: dict | None = None


def _emit_json(payload: dict) -> None:
    global _JSON_BUFFER
    if _OWNED_VIDEO_JSON:
        _JSON_BUFFER = payload
    else:
        print(json.dumps(payload, indent=2, ensure_ascii=False))


def _has_complete_identity(info: dict | None) -> bool:
    if not info:
        return False
    pid = info.get("pid")
    exe_path = info.get("exe_path")
    ct = info.get("create_time")
    return (
        type(pid) is int and pid > 0
        and isinstance(exe_path, str) and bool(exe_path.strip())
        and not isinstance(ct, bool) and isinstance(ct, (int, float))
        and math.isfinite(ct) and ct > 0
    )


def _same_target_identity(target: dict, curr: dict) -> bool:
    if target.get("pid") is not None and curr.get("pid") != target.get("pid"):
        return False
    exp_exe = target.get("exe_path")
    if exp_exe is not None:
        curr_exe = curr.get("exe_path")
        if not curr_exe or not frame_tracker._same_exe_path(curr_exe, exp_exe):
            return False
    exp_ct = target.get("create_time")
    if exp_ct is not None:
        curr_ct = curr.get("create_time")
        if curr_ct is None or not math.isfinite(curr_ct) or abs(curr_ct - exp_ct) > 0.001:
            return False
    return True


def _execute_with_after_screenshot(args, target, action_func):
    global _ACTION_STATE
    _ACTION_STATE["input_delivery"] = "UNKNOWN"
    _ACTION_STATE["ui_outcome"] = "UNKNOWN"
    _ACTION_STATE["after_screenshot"] = None
    _ACTION_STATE["after_screenshot_skipped"] = None
    after_shot = getattr(args, "after_screenshot", None)
    action_error = None
    res = None
    try:
        res = action_func()
        _ACTION_STATE["input_delivery"] = "DELIVERED"
        return res
    except Exception as exc:
        action_error = exc
        raise
    finally:
        if target and "hwnd" in target:
            if after_shot:
                try:
                    curr = _window_info(target["hwnd"])
                    # Revalidate full process identity before capturing to avoid capturing reused HWNDs
                    if not _same_target_identity(target, curr) or not _has_complete_identity(curr):
                        frame_tracker.clear_active_frame(target["hwnd"])
                        _ACTION_STATE["after_screenshot"] = None
                        _ACTION_STATE["after_screenshot_skipped"] = "Target process identity changed or unavailable"
                    else:
                        capture_window_isolated(target["hwnd"], after_shot)
                        w = curr["size"][0] if "size" in curr else (curr["rect"][2] - curr["rect"][0])
                        h = curr["size"][1] if "size" in curr else (curr["rect"][3] - curr["rect"][1])
                        new_meta = frame_tracker.FrameMetadata(
                            frame_id=uuid.uuid4().hex,
                            hwnd=curr["hwnd"],
                            pid=curr["pid"],
                            exe_path=curr["exe_path"],
                            create_time=float(curr["create_time"]),
                            rect=tuple(curr["rect"]),
                            size=(w, h),
                            timestamp=time.time(),
                            image_path=str(Path(after_shot).resolve()),
                        )
                        new_meta = frame_tracker.bind_frame_image(after_shot, new_meta)
                        frame_tracker.save_frame_metadata(after_shot, new_meta)
                        frame_tracker.record_active_frame(new_meta)
                        _ACTION_STATE["after_screenshot"] = after_shot
                except Exception as cap_err:
                    frame_tracker.clear_active_frame(target["hwnd"])
                    _ACTION_STATE["after_screenshot"] = None
                    if action_error is not None:
                        action_error.add_note(f"Diagnostic after-screenshot also failed: {cap_err}")
                    else:
                        raise
            else:
                # Actions without --after-screenshot consume and invalidate the previous active frame
                frame_tracker.clear_active_frame(target["hwnd"])

def _dispatch(args) -> int | None:
    cmd = args.command

    if cmd in ("apps", "launch"):
        return _dispatch_apps(args)

    if cmd == "record":
        import recording
        if args.record_command == "start":
            target = _resolve(args)
            _require_usable(target["hwnd"])
            result = recording.start_session(target, args.out, args.fps, args.crf, args.duration,
                                             args.ready_timeout, args.ffmpeg, args.threads, args.resize_policy)
        elif args.record_command == "status":
            result = recording.session_status(args.session)
        elif args.record_command == "stop":
            result = recording.stop_session(args.session, args.timeout)
        else:
            result = recording.mark_session(args.session, args.label)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.record_command in ("start", "stop") and result.get("status") == "failed":
            raise RuntimeError(result.get("error", "Recording failed"))
        return

    if cmd == "list":
        wins = list_windows(include_cloaked=args.all)
        if args.json:
            print(json.dumps(wins, indent=2, ensure_ascii=False))
            return
        print(f"Total visible windows: {len(wins)}")
        for w in wins:
            flags = "".join(f" [{f}]" for f in ("minimized", "cloaked") if w[f])
            print(f"[{w['hwnd']}] {w['proc']} - '{w['title']}' (Rect: {w['rect']}){flags}")
        return

    if cmd == "activate":
        target = _resolve(args)
        frame_tracker.clear_active_frame(target["hwnd"])
        activate_window(target["hwnd"], maximize=args.maximize)
        if _has_guard(args):
            _validate_target(args, _window_info(target["hwnd"]))
        print(f"Activated {_describe(target['hwnd'])}")
        return

    if cmd == "screenshot":
        if args.full:
            ox, oy = capture_screen(args.out)
            if args.json:
                print(json.dumps({"status": "captured", "mode": "full", "out": args.out, "origin": [ox, oy]}, indent=2))
            else:
                print(f"Captured all monitors to {args.out} (screen = pixel + origin ({ox}, {oy}))")
            return
        if not _has_selector(args):
            raise ValueError("Specify --hwnd, --title, or --proc for an isolated capture, or use --full")
        target = _resolve(args)
        capture_window_isolated(target["hwnd"], args.out, timeout=args.timeout)
        w, h = target["size"]
        frame_id = None
        if _has_complete_identity(target):
            frame_id = uuid.uuid4().hex
            meta = frame_tracker.FrameMetadata(
                frame_id=frame_id,
                hwnd=target["hwnd"],
                pid=target["pid"],
                exe_path=target["exe_path"],
                create_time=float(target["create_time"]),
                rect=tuple(target["rect"]),
                size=tuple(target["size"]),
                timestamp=time.time(),
                image_path=str(Path(args.out).resolve()),
            )
            meta = frame_tracker.bind_frame_image(args.out, meta)
            frame_tracker.save_frame_metadata(args.out, meta)
            frame_tracker.record_active_frame(meta)
        else:
            frame_tracker.clear_active_frame(target["hwnd"])
            print(
                "WARNING: Target process identity is unavailable (e.g. elevated window); "
                "screenshot saved without frame tracking.",
                file=sys.stderr,
            )
        if args.json:
            _emit_json({"status": "captured", "mode": "isolated", "hwnd": target["hwnd"],
                        "title": target.get("title"), "size": [w, h], "rect": target["rect"],
                        "out": args.out, "frame_id": frame_id,
                        "identity_available": frame_id is not None})
        else:
            tag = f" [frame: {frame_id[:8]}]" if frame_id else " [frame: unavailable]"
            print(f"Captured {_describe(target['hwnd'])} ({w}x{h}) to {args.out}{tag}")
        return

    if cmd == "scroll":
        if (args.x is None) != (args.y is None):
            raise ValueError("--x and --y must be given together")
        target = _resolve(args) if _has_selector(args) else None
        hwnd = target["hwnd"] if target else None
        frame = _validate_and_bind_frame(args, target) if target else None
        at = (args.x, args.y) if args.x is not None else None

        def _do_scroll():
            scroll_viewport(hwnd=hwnd, steps=args.steps, delta=args.delta, direction=args.direction,
                            delay=args.delay, mode=args.mode, at=at)

        _execute_with_after_screenshot(args, target, _do_scroll)
        where = _describe(hwnd) if hwnd else "current cursor/foreground"
        if getattr(args, "json", False):
            payload = {
                "status": "success",
                "command": "scroll",
                "input_delivery": "DELIVERED",
                "ui_outcome": "UNKNOWN",
                "direction": args.direction,
                "steps": args.steps,
                "target": {"hwnd": hwnd} if hwnd else None,
                "frame_id": frame.frame_id if frame else None,
                "after_screenshot": _ACTION_STATE.get("after_screenshot"),
            }
            if _ACTION_STATE.get("after_screenshot_skipped"):
                payload["after_screenshot_skipped"] = _ACTION_STATE["after_screenshot_skipped"]
            _emit_json(payload)
        else:
            print(f"Scrolled {args.direction} {args.steps} steps ({args.mode}) on {where}")
        return

    if cmd == "move":
        target = _resolve(args) if _has_selector(args) else None
        hwnd = target["hwnd"] if target else None
        frame = _validate_and_bind_frame(args, target) if target else None

        def _do_move():
            return move_coords(args.x, args.y, hwnd=hwnd, relative=args.relative, steps=args.steps)

        sx, sy = _execute_with_after_screenshot(args, target, _do_move)
        if getattr(args, "json", False):
            payload = {
                "status": "success",
                "command": "move",
                "input_delivery": "DELIVERED",
                "ui_outcome": "UNKNOWN",
                "coords": {"x": args.x, "y": args.y, "screen_x": sx, "screen_y": sy},
                "target": {"hwnd": hwnd} if hwnd else None,
                "frame_id": frame.frame_id if frame else None,
                "after_screenshot": _ACTION_STATE.get("after_screenshot"),
            }
            if _ACTION_STATE.get("after_screenshot_skipped"):
                payload["after_screenshot_skipped"] = _ACTION_STATE["after_screenshot_skipped"]
            _emit_json(payload)
        else:
            print(f"Moved cursor to screen ({sx}, {sy}) on {_describe(u32.WindowFromPoint(wintypes.POINT(sx, sy)))}")
        return

    if cmd == "targets":
        target = _resolve(args)
        frame = _validate_and_bind_frame(args, target)
        import uia_adapter
        res = uia_adapter.query_semantic_targets(
            hwnd=target["hwnd"],
            pid=target.get("pid"),
            name=args.query,
            pattern=None,
            control_type=args.control_type,
            exact=args.exact,
            include_offscreen=args.offscreen,
            max_results=args.max,
            frame_path=getattr(args, "frame", None) or (frame.image_path if frame else None),
        )
        if args.json:
            _emit_json(res)
        else:
            print(f"Discovered {res['returned']} targets for HWND {target['hwnd']}:")
            for c in res["candidates"]:
                off = " [OFFSCREEN]" if c["is_offscreen"] else ""
                print(f"[{c['id']}] {c['control_type']} '{c['name']}' at {c['box']} center {c['center']}{off}")
        return

    if cmd == "click-target":
        target = _resolve(args)
        frame = _validate_and_bind_frame(args, target)
        import uia_adapter
        cand = uia_adapter.resolve_candidate_or_raise(
            hwnd=target["hwnd"],
            target_id=args.target_id,
            frame_path=getattr(args, "frame", None) or (frame.image_path if frame else None),
        )
        left, top, right, bottom = cand.box
        width, height = target["size"]
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ValueError(f"Target bounds {cand.box} extend outside current window size {[width, height]}")
        x, y = cand.center[0], cand.center[1]
        if not (left <= x < right and top <= y < bottom):
            x, y = (left + right - 1) // 2, (top + bottom - 1) // 2

        if getattr(args, "preview", None):
            import annotate_screenshot
            src_img = getattr(args, "frame", None) or (frame.image_path if frame else None)
            if src_img and Path(src_img).exists():
                annotate_screenshot.annotate_screenshot(src_img, args.preview, mark_box=tuple(cand.box))

        def _do_click_target():
            return click_coords(x, y, hwnd=target["hwnd"], relative=True,
                                button=args.button, hold=args.hold)

        sx, sy = _execute_with_after_screenshot(args, target, _do_click_target)
        if getattr(args, "json", False):
            payload = {
                "status": "success",
                "command": "click-target",
                "target_id": args.target_id,
                "target_name": cand.name,
                "control_type": cand.control_type,
                "input_delivery": "DELIVERED",
                "ui_outcome": "UNKNOWN",
                "box": cand.box,
                "coords": {"x": x, "y": y, "screen_x": sx, "screen_y": sy},
                "target": {"hwnd": target["hwnd"], "size": [width, height]},
                "frame_id": frame.frame_id if frame else None,
                "after_screenshot": _ACTION_STATE.get("after_screenshot"),
            }
            if _ACTION_STATE.get("after_screenshot_skipped"):
                payload["after_screenshot_skipped"] = _ACTION_STATE["after_screenshot_skipped"]
            _emit_json(payload)
        else:
            print(f"Clicked target {args.target_id} ('{cand.name}') at ({x}, {y}) relative, screen ({sx}, {sy})")
        return

    if cmd == "click-box":
        if not _has_selector(args):
            raise ValueError("click-box requires an explicit window selector")
        target = _resolve(args)
        frame = _validate_and_bind_frame(args, target)
        left, top, right, bottom = args.box
        width, height = target["size"]
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ValueError("Box must be nonempty and wholly within the current window screenshot")
        x, y = (left + right - 1) // 2, (top + bottom - 1) // 2

        if getattr(args, "preview", None):
            import annotate_screenshot
            src_img = getattr(args, "frame", None) or (frame.image_path if frame else None)
            if src_img and Path(src_img).exists():
                annotate_screenshot.annotate_screenshot(src_img, args.preview, mark_box=tuple(args.box))

        def _do_click_box():
            return click_coords(x, y, hwnd=target["hwnd"], relative=True,
                                button=args.button, hold=args.hold)

        sx, sy = _execute_with_after_screenshot(args, target, _do_click_box)
        if getattr(args, "json", False):
            payload = {
                "status": "success",
                "command": "click-box",
                "input_delivery": "DELIVERED",
                "ui_outcome": "UNKNOWN",
                "box": [left, top, right, bottom],
                "coords": {"x": x, "y": y, "screen_x": sx, "screen_y": sy},
                "target": {"hwnd": target["hwnd"], "size": [width, height]},
                "frame_id": frame.frame_id if frame else None,
                "after_screenshot": _ACTION_STATE.get("after_screenshot"),
            }
            if _ACTION_STATE.get("after_screenshot_skipped"):
                payload["after_screenshot_skipped"] = _ACTION_STATE["after_screenshot_skipped"]
            _emit_json(payload)
        else:
            print(f"Clicked box center ({x}, {y}) relative, screen ({sx}, {sy})")
        return

    if cmd == "click":
        target = _resolve(args) if _has_selector(args) else None
        hwnd = target["hwnd"] if target else None
        frame = _validate_and_bind_frame(args, target) if target else None

        if getattr(args, "preview", None) and target:
            import annotate_screenshot
            src_img = getattr(args, "frame", None) or (frame.image_path if frame else None)
            if src_img and Path(src_img).exists():
                if args.relative:
                    mark_pt = (args.x, args.y)
                else:
                    left, top = target["rect"][0], target["rect"][1]
                    mark_pt = (args.x - left, args.y - top)
                annotate_screenshot.annotate_screenshot(src_img, args.preview, mark_point=mark_pt)

        def _do_click():
            return click_coords(args.x, args.y, hwnd=hwnd, relative=args.relative,
                                button=args.button, double=args.double, hold=args.hold)

        sx, sy = _execute_with_after_screenshot(args, target, _do_click)
        click_type = f"Double-{args.button}" if args.double else f"{args.button.capitalize()}"
        if getattr(args, "json", False):
            payload = {
                "status": "success",
                "command": "click",
                "input_delivery": "DELIVERED",
                "ui_outcome": "UNKNOWN",
                "coords": {"x": args.x, "y": args.y, "screen_x": sx, "screen_y": sy},
                "target": {"hwnd": hwnd} if hwnd else None,
                "frame_id": frame.frame_id if frame else None,
                "after_screenshot": _ACTION_STATE.get("after_screenshot"),
            }
            if _ACTION_STATE.get("after_screenshot_skipped"):
                payload["after_screenshot_skipped"] = _ACTION_STATE["after_screenshot_skipped"]
            _emit_json(payload)
        else:
            print(f"{click_type}-clicked screen ({sx}, {sy}) on {_describe(u32.WindowFromPoint(wintypes.POINT(sx, sy)))}")
        return

    if cmd == "drag":
        target = _resolve(args) if _has_selector(args) else None
        hwnd = target["hwnd"] if target else None
        frame = _validate_and_bind_frame(args, target) if target else None

        def _do_drag():
            return drag_coords(
                args.x1, args.y1, args.x2, args.y2,
                hwnd=hwnd, relative=args.relative,
                steps=args.steps, duration=args.duration,
                button=args.button, hold=args.hold,
            )

        (sx1, sy1), (sx2, sy2) = _execute_with_after_screenshot(args, target, _do_drag)
        hold_msg = f" with {args.hold}s hold" if args.hold > 0 else ""
        if getattr(args, "json", False):
            payload = {
                "status": "success",
                "command": "drag",
                "input_delivery": "DELIVERED",
                "ui_outcome": "UNKNOWN",
                "from": {"x": args.x1, "y": args.y1, "screen_x": sx1, "screen_y": sy1},
                "to": {"x": args.x2, "y": args.y2, "screen_x": sx2, "screen_y": sy2},
                "target": {"hwnd": hwnd} if hwnd else None,
                "frame_id": frame.frame_id if frame else None,
                "after_screenshot": _ACTION_STATE.get("after_screenshot"),
            }
            if _ACTION_STATE.get("after_screenshot_skipped"):
                payload["after_screenshot_skipped"] = _ACTION_STATE["after_screenshot_skipped"]
            _emit_json(payload)
        else:
            print(f"Dragged ({args.button}) from screen ({sx1}, {sy1}) to ({sx2}, {sy2}){hold_msg}")
        return

    if cmd in ("hotkey", "type"):
        target_hwnd = None
        target = None
        frame = None
        if _has_selector(args):
            target = _resolve(args)
            target_hwnd = target["hwnd"]
            frame = _validate_and_bind_frame(args, target)
            activate_window(target_hwnd)
            refreshed = _window_info(target_hwnd)
            if _has_guard(args):
                _validate_target(args, refreshed)
            frame_tracker.validate_frame_alignment(refreshed, frame)
            target = refreshed
        receiver = _describe(_foreground())

        def _do_input():
            if cmd == "hotkey":
                send_hotkey(args.keys, hwnd=target_hwnd)
            else:
                type_text(args.text, method=args.method, allow_clobber=args.clobber_clipboard, hwnd=target_hwnd)

        _execute_with_after_screenshot(args, target, _do_input)
        if getattr(args, "json", False):
            payload = {
                "status": "success",
                "command": cmd,
                "input_delivery": "DELIVERED",
                "ui_outcome": "UNKNOWN",
                "keys": args.keys if cmd == "hotkey" else None,
                "text_length": len(args.text) if cmd == "type" else None,
                "target": {"hwnd": target_hwnd} if target_hwnd else None,
                "frame_id": frame.frame_id if frame else None,
                "after_screenshot": _ACTION_STATE.get("after_screenshot"),
            }
            if _ACTION_STATE.get("after_screenshot_skipped"):
                payload["after_screenshot_skipped"] = _ACTION_STATE["after_screenshot_skipped"]
            _emit_json(payload)
        else:
            if cmd == "hotkey":
                print(f"Sent hotkey '{args.keys}' to {receiver}")
            else:
                print(f"Typed {len(args.text)} characters via {args.method} into {receiver}")
        return

    if cmd == "resize":
        target = _resolve(args)
        frame_tracker.clear_active_frame(target["hwnd"])
        l, t, r, b = resize_window(target["hwnd"], args.x, args.y, args.width, args.height)
        actual = (l, t, r - l, b - t)
        requested = (args.x, args.y, args.width, args.height)
        print(f"Resized HWND {target['hwnd']}: requested {requested}, actual {actual}")
        if actual != requested:
            print("WARNING: app clamped or adjusted geometry", file=sys.stderr)
        return

    raise ValueError(f"Unhandled command {cmd!r}")


def main(argv=None) -> int:
    global _ACTION_STATE, _OWNED_VIDEO_JSON, _JSON_BUFFER
    _ACTION_STATE = {
        "input_delivery": "REJECTED",
        "ui_outcome": "NOT_APPLIED",
        "after_screenshot": None,
        "after_screenshot_skipped": None,
    }
    _OWNED_VIDEO_JSON = False
    _JSON_BUFFER = None
    # Piped stdout defaults to the ANSI code page on Windows, which mangles window titles
    # and breaks consumers parsing `list --json` as UTF-8.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = _build_parser().parse_args(argv)
    needs_desktop = (
        args.command not in ("apps", "launch")
        and not (args.command == "record" and getattr(args, "record_command", None) in ("status", "stop", "mark"))
    )
    recorded = None
    owned_session = None
    result_code = 0
    try:
        if needs_desktop:
            ensure_desktop()
        if args.command in ("apps", "launch") and (args.record_session or args.video_out):
            raise ValueError("Recording options require a targeted UI action, not discovery/launch")
        if _has_guard(args) and not _has_selector(args):
            raise ValueError("Identity guards require --hwnd, --title or --proc")
        if args.record_session and args.video_out:
            raise ValueError("Use either --record-session or --video-out")
        if args.video_out:
            if args.command not in ("activate", "resize", "move", "click", "click-box", "click-target", "drag", "scroll", "hotkey", "type"):
                raise ValueError("--video-out requires a targeted UI action")
            if not math.isfinite(args.video_tail) or not 0 <= args.video_tail <= 10:
                raise ValueError("--video-tail must be finite and between 0 and 10 seconds")
            import recording
            target = _resolve(args)
            _require_usable(target["hwnd"])
            owned_session = recording.start_session(target, args.video_out, fps=args.video_fps, crf=args.video_crf,
                                                    duration=args.video_duration, detached=False)
            # Resolve once: title changes or new matching windows must not redirect the action.
            args.hwnd, args.title, args.proc = target["hwnd"], None, None
            recorded = owned_session
            if getattr(args, "json", False):
                _OWNED_VIDEO_JSON = True
            if recorded["status"] != "recording":
                raise RuntimeError("Recording ended before the action could start")
        elif args.record_session:
            import recording
            recorded = recording.session_status(args.record_session)
            if recorded["status"] != "recording":
                raise RuntimeError(f"Recording session is {recorded['status']}; cannot attach an action")
        if recorded:
            recording.append_event(recorded, "action_started", command=args.command,
                                   text_characters=len(args.text) if args.command == "type" else None)
        dispatched = _dispatch(args)
        if dispatched is not None:
            result_code = dispatched
        if recorded:
            recording.append_event(recorded, "action_completed", command=args.command)
    except (RuntimeError, ValueError, LookupError, OSError, ImportError) as exc:
        if getattr(args, "json", False):
            delivery = _ACTION_STATE.get("input_delivery", "REJECTED")
            outcome = _ACTION_STATE.get("ui_outcome", "NOT_APPLIED")
            err_payload = {
                "status": "operational_error",
                "command": getattr(args, "command", None),
                "input_delivery": delivery,
                "ui_outcome": outcome,
                "error": str(exc),
                "after_screenshot": _ACTION_STATE.get("after_screenshot"),
            }
            if _ACTION_STATE.get("after_screenshot_skipped"):
                err_payload["after_screenshot_skipped"] = _ACTION_STATE["after_screenshot_skipped"]
            _emit_json(err_payload)
        print(f"ERROR: {exc}", file=sys.stderr)
        if recorded:
            try:
                recording.append_event(recorded, "action_failed", command=args.command, error=str(exc))
            except (RuntimeError, ValueError, OSError) as log_exc:
                print(f"ERROR: Recording event logging failed: {log_exc}", file=sys.stderr)
        result_code = 1
    finally:
        if owned_session:
            final = None
            try:
                time.sleep(args.video_tail)
                final = recording.stop_session(owned_session["session_file"])
                if _OWNED_VIDEO_JSON:
                    combined = dict(_JSON_BUFFER) if _JSON_BUFFER is not None else {
                        "status": "operational_error" if result_code else "success",
                        "command": getattr(args, "command", None),
                    }
                    combined["recording"] = final
                    print(json.dumps(combined, ensure_ascii=False, indent=2))
                else:
                    print(json.dumps({"recording": final}, ensure_ascii=False, indent=2))
                if final["status"] == "failed":
                    raise RuntimeError(final.get("error", "Recording failed"))
                if final["stop_reason"] != "requested" and result_code == 0:
                    raise RuntimeError(f"Recording ended early ({final['stop_reason']}); action coverage is incomplete")
            except (RuntimeError, ValueError, OSError) as exc:
                if _OWNED_VIDEO_JSON and final is None:
                    combined = dict(_JSON_BUFFER) if _JSON_BUFFER is not None else {
                        "status": "operational_error",
                        "command": getattr(args, "command", None),
                    }
                    combined["recording"] = {"status": "failed", "error": str(exc)}
                    print(json.dumps(combined, ensure_ascii=False, indent=2))
                print(f"ERROR: Recording cleanup failed: {exc}", file=sys.stderr)
                result_code = 1
        _OWNED_VIDEO_JSON = False
        _JSON_BUFFER = None
    return result_code


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--capture-worker":
        try:
            _capture_window_direct(int(sys.argv[2]), sys.argv[3])
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            sys.exit(1)
        sys.exit(0)
    sys.exit(main())
