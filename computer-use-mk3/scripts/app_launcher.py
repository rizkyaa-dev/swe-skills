"""Resolve, attach or launch an application, then verify its owning process/window."""

from __future__ import annotations

import inspect
import math
import os
import subprocess
import time
from pathlib import Path

import psutil
import win32api

from app_discovery import AppCandidate, find_apps, public_discovery, validate_candidate
from windows_backend import (
    _foreground, _process_identity, _window_info, activate_window, assert_window_identity, ensure_desktop, list_windows, same_executable,
)


class AppLaunchError(RuntimeError):
    def __init__(self, status: str, message: str, **details):
        super().__init__(message)
        self.result = {"status": status, "error": message, **details}


def _select(name: str | None, exe: str | None) -> tuple[AppCandidate, dict | None]:
    if bool(name) == bool(exe):
        raise ValueError("Supply exactly one of name or exe")
    if exe:
        candidate = validate_candidate(Path(exe).stem, AppCandidate(Path(exe).stem, exe,
                                       ["explicit executable path"]), explicit=True)
        if candidate.validation != "valid":
            raise AppLaunchError(candidate.validation, candidate.reason, candidate=candidate.public())
        return candidate, None
    discovery = find_apps(name)
    public = public_discovery(discovery)
    if not discovery["coverage_complete"]:
        raise AppLaunchError("discovery_incomplete", "Discovery could not read every selected source", discovery=public)
    candidates = [candidate for candidate in discovery["candidates"]
                  if candidate.validation == "valid" and candidate.exact_name]
    if len(candidates) > 1:
        raise AppLaunchError("ambiguous", "Multiple application launch specifications match; supply --exe", discovery=public)
    if not candidates:
        exact = [candidate for candidate in discovery["candidates"] if candidate.exact_name]
        status = "identity_mismatch" if any(c.validation == "identity_mismatch" for c in exact) else \
                 "unsupported" if any(c.validation == "unsupported" for c in exact) else "not_found"
        raise AppLaunchError(status, "No verified exact application match", discovery=public)
    return candidates[0], public


def _running(candidate: AppCandidate) -> list[dict]:
    matches = []
    expected_args = win32api.CommandLineToArgv('"app.exe" ' + candidate.arguments)[1:] if candidate.arguments else None
    for process in psutil.process_iter(["pid"], ad_value=None):
        # A fresh Process instance avoids process_iter's cached identity across PID reuse.
        info = _process_identity(process.pid)
        if not info["exe_path"] and info["proc"].casefold() == Path(candidate.exe_path).name.casefold():
            raise AppLaunchError("identity_unavailable", "An existing process may be the target, but its executable is unreadable")
        if not same_executable(info["exe_path"], candidate.exe_path):
            continue
        if info["create_time"] is None:
            raise AppLaunchError("identity_unavailable", "Existing application process instance is unreadable")
        if expected_args is not None:
            try:
                arguments = psutil.Process(process.pid).cmdline()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                arguments = None
            if not arguments:
                raise AppLaunchError("identity_unavailable", "Existing application arguments cannot be verified")
            if arguments[1:] != expected_args:
                continue
        matches.append({"pid": process.pid, "exe_path": info["exe_path"], "create_time": info["create_time"]})
    return matches


def _matching_windows(candidate: AppCandidate, processes: list[dict]) -> list[dict]:
    instances = {process["pid"]: process for process in processes}
    result = []
    for window in list_windows():
        if not window.get("exe_path") and (window.get("proc") or "").casefold() == Path(candidate.exe_path).name.casefold():
            raise AppLaunchError("identity_unavailable", "Target window executable metadata cannot be read")
        process = instances.get(window["pid"])
        if process and same_executable(window.get("exe_path"), candidate.exe_path):
            assert_window_identity(window, **process)
            result.append(window)
    return result


def _choose_window(windows: list[dict]) -> dict | None:
    if not windows:
        return None
    if len({window["pid"] for window in windows}) > 1:
        raise AppLaunchError("ambiguous", "Multiple running application instances have windows", windows=windows)
    # Prefer the app's active owned dialog, then its one main window. Never use a title substring.
    foreground = _foreground()
    focused = [window for window in windows if window["hwnd"] == foreground]
    if len(focused) == 1:
        return focused[0]
    owned = {window["hwnd"] for window in windows}
    primary = [window for window in windows if window.get("owner_hwnd") not in owned]
    if len(primary) == 1:
        return primary[0]
    if len(windows) == 1:
        return windows[0]
    raise AppLaunchError("ambiguous", "Multiple application windows match; choose a specific window", windows=windows)


def _attach(window: dict, candidate: AppCandidate) -> dict:
    expected = {"pid": window["pid"], "exe_path": candidate.exe_path, "create_time": window["create_time"]}
    assert_window_identity(_window_info(window["hwnd"]), **expected)
    if "allow_owned" in inspect.signature(activate_window).parameters:
        activate_window(window["hwnd"], allow_owned=True)
    else:
        activate_window(window["hwnd"])
    fresh = _window_info(window["hwnd"])
    assert_window_identity(fresh, **expected)
    foreground = _foreground()
    if foreground != window["hwnd"]:
        # Activation may reveal an owned startup dialog that was not previously foreground.
        foreground_window = _window_info(foreground)
        assert_window_identity(foreground_window, **expected)
        fresh = foreground_window
    return fresh


def _is_in_job() -> bool:
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
        in_job = wintypes.BOOL()
        if k32.IsProcessInJob(k32.GetCurrentProcess(), None, ctypes.byref(in_job)):
            return bool(in_job.value)
    except Exception:
        pass
    return False


def _qualify_wmi_desktop(target_desktop: str | None) -> str | None:
    if not target_desktop:
        return None
    return target_desktop if "\\" in target_desktop else f"WinSta0\\{target_desktop}"


def _spawn_wmi(command_line: str, cwd: str | None, environment: dict | None, target_desktop: str | None):
    try:
        import win32api
        import win32con
        import win32com.client

        wmi = win32com.client.GetObject(r"winmgmts:\\.\root\cimv2")
        proc_mgr = wmi.Get("Win32_Process")
        in_p = proc_mgr.Methods_("Create").InParameters.SpawnInstance_()
        in_p.CommandLine = command_line
        if cwd:
            in_p.CurrentDirectory = cwd
        startup = wmi.Get("Win32_ProcessStartup").SpawnInstance_()
        wmi_desktop = _qualify_wmi_desktop(target_desktop)
        if wmi_desktop:
            startup.WinstationDesktop = wmi_desktop
        if environment:
            startup.EnvironmentVariables = [f"{k}={v}" for k, v in environment.items()]
        in_p.ProcessStartupInformation = startup
        res = proc_mgr.ExecMethod_("Create", in_p)
        if res.ReturnValue == 0 and res.ProcessId:
            pid = res.ProcessId
            hp = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION | win32con.SYNCHRONIZE, False, pid)
            return pid, hp
    except Exception:
        pass
    return None


def _spawn(candidate: AppCandidate):
    environment = os.environ.copy()
    if candidate.environment_path:
        environment["PATH"] = os.path.expandvars(candidate.environment_path) + os.pathsep + environment.get("PATH", "")
    # Keep raw shortcut arguments verbatim; executable is explicit and shell interpretation is disabled.
    command_line = subprocess.list2cmdline([candidate.exe_path])
    if candidate.arguments:
        command_line += " " + candidate.arguments

    # If running un-mocked on Windows, ensure the child process is bound to the
    # interactive input desktop so its GUI window is created on the correct desktop.
    if getattr(subprocess.Popen, "__module__", None) == "subprocess":
        try:
            import pywintypes
            import win32api
            import win32con
            import win32process
        except ImportError:
            pywintypes = win32api = win32con = win32process = None

        if win32process is not None:
            target_desktop = ensure_desktop()
            si = win32process.STARTUPINFO()
            si.lpDesktop = target_desktop

            hp = None
            pid = None

            if _is_in_job():
                try:
                    hp, ht, pid, tid = win32process.CreateProcess(
                        None, command_line, None, None, False, win32process.CREATE_BREAKAWAY_FROM_JOB, environment, candidate.working_directory, si
                    )
                    if hasattr(ht, "Close"):
                        ht.Close()
                    else:
                        win32api.CloseHandle(ht)
                except (pywintypes.error, OSError):
                    wmi_res = _spawn_wmi(command_line, candidate.working_directory,
                                         environment if candidate.environment_path else None, target_desktop)
                    if wmi_res:
                        pid, hp = wmi_res

            if not hp:
                try:
                    hp, ht, pid, tid = win32process.CreateProcess(
                        None, command_line, None, None, False, 0, environment, candidate.working_directory, si
                    )
                except pywintypes.error as exc:
                    raise OSError(exc.winerror, exc.strerror) from exc
                if hasattr(ht, "Close"):
                    ht.Close()
                else:
                    win32api.CloseHandle(ht)

            class _Win32Process:
                def __init__(self, p_pid, handle):
                    self.pid = p_pid
                    self._handle = handle

                def poll(self):
                    code = win32process.GetExitCodeProcess(self._handle)
                    return None if code == win32con.STILL_ACTIVE else code

                def close(self):
                    handle = self._handle
                    self._handle = None
                    if handle is not None and hasattr(handle, "Close"):
                        try:
                            handle.Close()
                        except Exception:
                            pass

                def __del__(self):
                    self.close()

            return _Win32Process(pid, hp)

    return subprocess.Popen(command_line, executable=candidate.exe_path, shell=False,
                            cwd=candidate.working_directory, env=environment,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def launch_app(*, name: str | None = None, exe: str | None = None,
               wait_window: bool = True, timeout: float = 15.0) -> dict:
    if not math.isfinite(timeout) or not 0 < timeout <= 120:
        raise ValueError("timeout must be finite, greater than zero and at most 120 seconds")
    candidate, discovery = _select(name, exe)
    # Re-resolve shortcuts and paths immediately before any mutation.
    fresh, _ = _select(name, exe)
    if (not same_executable(candidate.exe_path, fresh.exe_path) or
            (candidate.arguments, candidate.working_directory, candidate.environment_path) !=
            (fresh.arguments, fresh.working_directory, fresh.environment_path)):
        raise AppLaunchError("identity_mismatch", "Application launch specification changed during discovery")
    candidate = fresh
    base = {"application": candidate.public(), "discovery": discovery,
            "visual_verified": False, "attached_existing": False}
    running = _running(candidate)
    window = _choose_window(_matching_windows(candidate, running))
    if window:
        return {**base, "status": "window_verified", "attached_existing": True,
                "window": _attach(window, candidate)}
    if running:
        raise AppLaunchError("process_started_no_window", "Application is already running without a targetable window; no duplicate was launched",
                             **base, attached_processes=running)
    try:
        process = _spawn(candidate)
    except OSError as exc:
        raise AppLaunchError("launch_failed", f"Executable launch failed (Windows error {getattr(exc, 'winerror', None) or exc.errno})", **base) from exc
    if not wait_window:
        if hasattr(process, "close"):
            process.close()
        return {**base, "status": "process_started", "spawned_pid": process.pid}
    deadline = time.monotonic() + timeout
    try:
        while True:
            running = _running(candidate)
            window = _choose_window(_matching_windows(candidate, running))
            if window:
                return {**base, "status": "window_verified", "spawned_pid": process.pid,
                        "window": _attach(window, candidate)}
            if process.poll() is not None and not running:
                raise AppLaunchError("process_exited", "Launched process exited before a verified application window appeared",
                                     **base, spawned_pid=process.pid)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AppLaunchError("process_started_no_window", "Timed out waiting for the verified application window",
                                     **base, spawned_pid=process.pid)
            time.sleep(min(0.2, remaining))
    finally:
        if hasattr(process, "close"):
            process.close()
