"""UI Automation semantic targeting adapter for computer-use-mk3.

Integrates standard Windows UI Automation via PowerShell .NET to provide
reliable semantic control discovery and execution, preventing fragile visual
coordinate guessing while preserving mk3 guarded input, frame integrity,
and outcome validation contracts.
"""

from __future__ import annotations

import json
import logging
import math
import os
import subprocess
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import frame_tracker
from frame_tracker import get_active_frame, validate_frame_alignment
from windows_backend import find_window

logger = logging.getLogger(__name__)

# Static trusted PowerShell script for querying UI Automation tree.
# Dynamic parameters are passed strictly via STDIN as JSON to prevent injection.
_UIA_DISCOVERY_PS = """
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class User32 {
    [DllImport("user32.dll", SetLastError = true)]
    public static extern IntPtr OpenInputDesktop(uint dwFlags, bool fInherit, uint dwDesiredAccess);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool SetThreadDesktop(IntPtr hDesktop);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool CloseDesktop(IntPtr hDesktop);
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool SetProcessDpiAwarenessContext(IntPtr value);
}
'@

# Align PowerShell subprocess DPI awareness with windows_backend (PER_MONITOR_AWARE_V2 = -4)
[User32]::SetProcessDpiAwarenessContext([IntPtr](-4)) | Out-Null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

# Attach to input desktop BEFORE loading UIAutomation assemblies (requires -Mta on PS 5.1)
$desktopBindError = $null
$hDesk = [User32]::OpenInputDesktop(0, $false, 0x1ff)
if ($hDesk -ne [IntPtr]::Zero) {
    $bound = [User32]::SetThreadDesktop($hDesk)
    if (-not $bound) {
        $desktopBindError = [System.Runtime.InteropServices.Marshal]::GetLastWin32Error()
        [User32]::CloseDesktop($hDesk) | Out-Null
    }
}

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

$rawInput = [Console]::In.ReadToEnd()
$query = $rawInput | ConvertFrom-Json

$hwndVal = [Int64]$query.hwnd
$root = if ($hwndVal -gt 0) {
    [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$hwndVal)
} else {
    $null
}
if ($null -eq $root) {
    $msg = 'Window element not found'
    if ($null -ne $desktopBindError) {
        $msg = "$msg (SetThreadDesktop failed with Win32 error $desktopBindError)"
    }
    [pscustomobject]@{ error = $msg } | ConvertTo-Json
    exit 0
}

if ($query.pid -and ($root.Current.ProcessId -ne [int]$query.pid)) {
    [pscustomobject]@{ error = 'PID mismatch' } | ConvertTo-Json
    exit 0
}

# Wake up accessibility tree (especially for Chrome web contents)
if ($query.wake_tree) {
    $docCond = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Document
    )
    $null = $root.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $docCond)
    Start-Sleep -Milliseconds 250
}

$scope = [System.Windows.Automation.TreeScope]::Descendants
$conditions = New-Object System.Collections.Generic.List[System.Windows.Automation.Condition]

if ($query.name -and $query.exact) {
    $conditions.Add((New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::NameProperty, [string]$query.name)))
}

if ($query.control_type) {
    $ctField = [System.Windows.Automation.ControlType].GetField([string]$query.control_type)
    if ($null -ne $ctField) {
        $ctVal = $ctField.GetValue($null)
        $conditions.Add((New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, $ctVal)))
    }
}

$cond = [System.Windows.Automation.Condition]::TrueCondition
if ($conditions.Count -eq 1) {
    $cond = $conditions[0]
} elseif ($conditions.Count -gt 1) {
    $cond = New-Object System.Windows.Automation.AndCondition($conditions.ToArray())
}

$pattern = if ($query.pattern) { [string]$query.pattern } else { $null }
$regexObj = $null
if ($pattern) {
    try {
        $regexObj = New-Object System.Text.RegularExpressions.Regex($pattern, [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)
    } catch {
        [pscustomobject]@{ error = "Invalid regex pattern: $($_.Exception.Message)" } | ConvertTo-Json
        exit 0
    }
}
$substring = if (-not $pattern -and $query.name -and -not $query.exact) { [string]$query.name } else { $null }
$includeOffscreen = [bool]$query.include_offscreen
$hasWinRect = ($null -ne $query.win_rect) -and ($query.win_rect.Count -eq 4)
$winLeft = if ($hasWinRect) { [int]$query.win_rect[0] } else { 0 }
$winTop = if ($hasWinRect) { [int]$query.win_rect[1] } else { 0 }
$winW = if ($hasWinRect) { [int]$query.win_rect[2] } else { 0 }
$winH = if ($hasWinRect) { [int]$query.win_rect[3] } else { 0 }

$elements = $root.FindAll($scope, $cond)
$maxResults = if ($query.max_results -and [int]$query.max_results -gt 0) { [int]$query.max_results } else { 100 }
$results = New-Object System.Collections.Generic.List[object]

for ($i = 0; $i -lt $elements.Count; $i++) {
    try {
        $el = $elements[$i]
        $cur = $el.Current
        $name = [string]$cur.Name

        if ($null -ne $regexObj) {
            if (-not $regexObj.IsMatch($name)) {
                continue
            }
        } elseif ($null -ne $substring) {
            if ($name.IndexOf($substring, [System.StringComparison]::OrdinalIgnoreCase) -lt 0) {
                continue
            }
        }

        $rect = $cur.BoundingRectangle
        $invalidRect = ([double]::IsInfinity($rect.X) -or [double]::IsNaN($rect.X) -or
                        [double]::IsInfinity($rect.Y) -or [double]::IsNaN($rect.Y) -or
                        [double]::IsInfinity($rect.Width) -or [double]::IsNaN($rect.Width) -or
                        [double]::IsInfinity($rect.Height) -or [double]::IsNaN($rect.Height))
        if ($invalidRect) {
            if (-not $includeOffscreen) { continue }
            $bx = 0; $by = 0; $bw = 0; $bh = 0
            $isOff = $true
        } else {
            $bx = [int]$rect.X; $by = [int]$rect.Y; $bw = [int]$rect.Width; $bh = [int]$rect.Height
            $isOff = [bool]$cur.IsOffscreen -or ($bw -le 0) -or ($bh -le 0)
        }

        if (-not $includeOffscreen) {
            if ($isOff) { continue }
            if ($hasWinRect) {
                $rx = $bx - $winLeft
                $ry = $by - $winTop
                if ($rx -lt 0 -or $ry -lt 0 -or ($rx + $bw) -gt $winW -or ($ry + $bh) -gt $winH) {
                    continue
                }
            }
        }

        $rid = $el.GetRuntimeId()
        $ridStr = if ($null -ne $rid) { $rid -join '.' } else { "" }

        $parentName = ""
        $parentType = ""
        try {
            $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
            $parent = $walker.GetParent($el)
            if ($null -ne $parent) {
                $parentName = [string]$parent.Current.Name
                $parentType = $parent.Current.ControlType.ProgrammaticName.Replace('ControlType.', '')
            }
        } catch {}

        $results.Add([pscustomobject]@{
            name = $name
            control_type = $cur.ControlType.ProgrammaticName.Replace('ControlType.', '')
            is_offscreen = $isOff
            is_enabled = [bool]$cur.IsEnabled
            bounds = @($bx, $by, $bw, $bh)
            automation_id = [string]$cur.AutomationId
            runtime_id = $ridStr
            parent_name = $parentName
            parent_type = $parentType
        })

        if ($results.Count -ge $maxResults) {
            break
        }
    } catch {}
}

[pscustomobject]@{
    total_found = $elements.Count
    returned = $results.Count
    candidates = @($results.ToArray())
} | ConvertTo-Json -Depth 5
"""


def _get_target_cache_dir() -> Path:
    from frame_tracker import _get_active_frame_dir
    d = _get_active_frame_dir() / "target_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _get_target_cache_path(hwnd: int) -> Path:
    return _get_target_cache_dir() / f"{hwnd}.json"


def _persist_target_cache(hwnd: int, data: Dict[str, Any]) -> None:
    try:
        p = _get_target_cache_path(hwnd)
        serializable = {
            "frame_id": data.get("frame_id"),
            "frame_path": data.get("frame_path"),
            "pid": data.get("pid"),
            "exe_path": data.get("exe_path"),
            "create_time": data.get("create_time"),
            "window_rect": data.get("window_rect"),
            "targets": {tid: c.to_dict() for tid, c in data.get("targets", {}).items()},
        }
        tmp = p.with_name(f"{p.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
        try:
            tmp.write_text(json.dumps(serializable, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, p)
        finally:
            tmp.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning(f"Failed to persist target cache: {exc}")


def _load_persisted_target_cache(hwnd: int) -> Optional[Dict[str, Any]]:
    try:
        p = _get_target_cache_path(hwnd)
        if not p.is_file():
            return None
        raw = json.loads(p.read_text(encoding="utf-8"))
        targets = {}
        for tid, cd in raw.get("targets", {}).items():
            targets[tid] = TargetCandidate(**cd)
        return {
            "frame_id": raw.get("frame_id"),
            "frame_path": raw.get("frame_path"),
            "pid": raw.get("pid"),
            "exe_path": raw.get("exe_path"),
            "create_time": raw.get("create_time"),
            "window_rect": raw.get("window_rect"),
            "targets": targets,
        }
    except (OSError, json.JSONDecodeError, TypeError, KeyError) as exc:
        logger.warning(f"Failed to load persisted target cache: {exc}")
        return None

# Target cache keyed by HWND: { hwnd: { "frame_id": ..., "frame_path": ..., "window_rect": ..., "targets": { target_id: TargetCandidate } } }
_TARGET_CACHE: Dict[int, Dict[str, Any]] = {}


@dataclass
class TargetCandidate:
    id: str
    name: str
    control_type: str
    box: List[int]  # [left, top, right, bottom] window-relative
    center: List[int]  # [center_x, center_y] window-relative
    screen_bounds: List[int]  # [x, y, w, h] screen-absolute
    is_offscreen: bool
    is_enabled: bool
    automation_id: str = ""
    runtime_id: str = ""
    parent_name: str = ""
    parent_type: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def query_semantic_targets(
    hwnd: int,
    pid: Optional[int] = None,
    name: Optional[str] = None,
    pattern: Optional[str] = None,
    control_type: Optional[str] = None,
    exact: bool = False,
    include_offscreen: bool = False,
    max_results: int = 50,
    timeout_sec: float = 12.0,
    frame_path: Optional[str] = None,
    wake_tree: bool = True,
    *,
    update_cache: bool = True,
) -> Dict[str, Any]:
    """Discover semantic targets for a window using Windows UI Automation.

    Coordinates are mapped directly to window-relative pixels matching
    isolated PrintWindow screenshots and existing mk3 click-box bounds.
    """
    if type(max_results) is not int or max_results <= 0:
        raise ValueError("max_results must be a positive integer")

    win_info = find_window(hwnd=hwnd)
    if not win_info:
        raise RuntimeError(f"Window HWND {hwnd} does not exist or cannot be inspected.")

    if pid and win_info.get("pid") != pid:
        raise RuntimeError(f"Window PID mismatch: expected {pid}, got {win_info.get('pid')}")

    # Validate against active frame if provided or cached
    if frame_path:
        frame_meta = frame_tracker.load_frame_metadata(frame_path)
        if frame_meta is None:
            raise ValueError(f"Specified frame image does not exist, has mismatched bytes, or is unreadable: {frame_path}")
        validate_frame_alignment(win_info, frame_meta)
    else:
        frame_meta = get_active_frame(hwnd)
        if frame_meta is not None:
            validate_frame_alignment(win_info, frame_meta)

    win_rect = win_info.get("rect", [0, 0, 0, 0])
    win_left, win_top = win_rect[0], win_rect[1]
    win_width = win_rect[2] - win_rect[0]
    win_height = win_rect[3] - win_rect[1]

    payload = {
        "hwnd": hwnd,
        "pid": pid or win_info.get("pid"),
        "name": name,
        "pattern": pattern,
        "control_type": control_type,
        "exact": exact,
        "include_offscreen": include_offscreen,
        "win_rect": [win_left, win_top, win_width, win_height],
        "max_results": max_results,
        "wake_tree": wake_tree,
    }

    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Mta", "-Command", _UIA_DISCOVERY_PS],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"UI Automation query timed out after {timeout_sec}s") from exc

    if proc.returncode != 0:
        raise RuntimeError(f"PowerShell UIA query failed: {proc.stderr.strip()}")

    out_text = proc.stdout.strip()
    if not out_text:
        return {"status": "success", "hwnd": hwnd, "total_found": 0, "returned": 0, "candidates": []}

    try:
        data = json.loads(out_text)
    except Exception as exc:
        raise RuntimeError(f"Failed to parse UIA output JSON: {out_text[:200]}") from exc

    if "error" in data:
        raise RuntimeError(f"UIA Error: {data['error']}")

    raw_candidates = data.get("candidates", [])
    if isinstance(raw_candidates, dict):
        raw_candidates = [raw_candidates]

    parsed_candidates: List[TargetCandidate] = []
    candidates_by_id: Dict[str, TargetCandidate] = {}

    for raw in raw_candidates:
        sb = raw.get("bounds", [0, 0, 0, 0])
        sx, sy, sw, sh = sb[0], sb[1], sb[2], sb[3]

        # Calculate window-relative coordinates
        rx = sx - win_left
        ry = sy - win_top
        r_right = rx + sw
        r_bottom = ry + sh
        center_x = rx + sw // 2
        center_y = ry + sh // 2

        is_off = bool(raw.get("is_offscreen", False))
        if sw <= 0 or sh <= 0:
            is_off = True

        # Check if bounds are outside window area
        if rx < 0 or ry < 0 or r_right > win_width or r_bottom > win_height:
            if not include_offscreen:
                continue

        if is_off and not include_offscreen:
            continue

        c_id = f"target-{len(parsed_candidates) + 1}"
        candidate = TargetCandidate(
            id=c_id,
            name=raw.get("name", ""),
            control_type=raw.get("control_type", ""),
            box=[rx, ry, r_right, r_bottom],
            center=[center_x, center_y],
            screen_bounds=[sx, sy, sw, sh],
            is_offscreen=is_off,
            is_enabled=bool(raw.get("is_enabled", True)),
            automation_id=raw.get("automation_id", ""),
            runtime_id=raw.get("runtime_id", ""),
            parent_name=raw.get("parent_name", ""),
            parent_type=raw.get("parent_type", ""),
        )
        parsed_candidates.append(candidate)
        candidates_by_id[c_id] = candidate

    if update_cache:
        # Cache targets for subsequent click-target call
        entry = {
            "frame_id": frame_meta.frame_id if frame_meta else None,
            "frame_path": frame_path,
            "pid": win_info.get("pid"),
            "exe_path": win_info.get("exe_path"),
            "create_time": win_info.get("create_time"),
            "window_rect": win_rect,
            "targets": candidates_by_id,
        }
        _TARGET_CACHE[hwnd] = entry
        _persist_target_cache(hwnd, entry)

    return {
        "status": "success",
        "hwnd": hwnd,
        "frame_id": frame_meta.frame_id if frame_meta else None,
        "total_found": data.get("total_found", len(parsed_candidates)),
        "returned": len(parsed_candidates),
        "candidates": [c.to_dict() for c in parsed_candidates],
    }


def get_cached_candidate(hwnd: int, target_id: str) -> Optional[TargetCandidate]:
    """Retrieve a cached target candidate by ID for a given window."""
    entry = _TARGET_CACHE.get(hwnd)
    if not entry:
        entry = _load_persisted_target_cache(hwnd)
        if entry:
            _TARGET_CACHE[hwnd] = entry
    if not entry:
        return None
    return entry.get("targets", {}).get(target_id)


def resolve_candidate_or_raise(
    hwnd: int,
    target_id: str,
    frame_path: Optional[str] = None,
    recheck_live: bool = True,
) -> TargetCandidate:
    """Resolve target candidate by ID, validating against cached frame and live window geometry."""
    win_info = find_window(hwnd=hwnd)
    if not win_info:
        raise RuntimeError(f"Window HWND {hwnd} does not exist.")

    # Validate frame alignment
    if frame_path:
        frame_meta = frame_tracker.load_frame_metadata(frame_path)
        if frame_meta is None:
            raise ValueError(f"Specified frame image does not exist, has mismatched bytes, or is unreadable: {frame_path}")
        validate_frame_alignment(win_info, frame_meta)
        bound_frame = frame_meta
    else:
        active = get_active_frame(hwnd)
        if not active:
            raise RuntimeError(f"No active frame observation found for HWND {hwnd}; pass --frame.")
        validate_frame_alignment(win_info, active)
        bound_frame = active

    cached = get_cached_candidate(hwnd, target_id)
    if not cached:
        raise ValueError(
            f"Target ID '{target_id}' not found in active target cache for HWND {hwnd}. "
            f"Run 'targets' first to discover current UI targets."
        )

    # Check cached frame, identity, and geometry match current observation
    cache_entry = _TARGET_CACHE.get(hwnd, {})
    cached_frame_id = cache_entry.get("frame_id")
    if cached_frame_id is not None and bound_frame and cached_frame_id != bound_frame.frame_id:
        raise RuntimeError(
            f"Target cache belongs to an older frame ({cached_frame_id} vs {bound_frame.frame_id}). "
            f"Run 'targets' on the current frame."
        )
    cached_pid = cache_entry.get("pid")
    if cached_pid is not None and win_info.get("pid") != cached_pid:
        raise RuntimeError("Window PID changed since target discovery; run 'targets' again.")
    cached_ct = cache_entry.get("create_time")
    actual_ct = win_info.get("create_time")
    if cached_ct is not None and (actual_ct is None or not math.isfinite(actual_ct) or abs(actual_ct - cached_ct) > 0.001):
        raise RuntimeError("Window process instance changed since target discovery; run 'targets' again.")
    cached_rect = cache_entry.get("window_rect")
    curr_rect = win_info.get("rect")
    if cached_rect and curr_rect and cached_rect != curr_rect:
        raise RuntimeError(
            f"Window geometry changed since target discovery: cached {cached_rect} vs current {curr_rect}. "
            f"Run 'targets' again to refresh UI coordinates."
        )

    if cached.is_offscreen:
        raise RuntimeError(f"Target '{target_id}' ({cached.name}) is currently offscreen.")

    if not cached.is_enabled:
        raise RuntimeError(f"Target '{target_id}' ({cached.name}) is disabled.")

    if recheck_live:
        if not cached.runtime_id:
            raise RuntimeError("Target runtime identity is unavailable; discover targets again.")
        live = query_semantic_targets(
            hwnd, pid=win_info.get("pid"), name=cached.name,
            control_type=cached.control_type, exact=True, include_offscreen=True,
            max_results=200, frame_path=frame_path or bound_frame.image_path,
            update_cache=False,
        )
        matches = [item for item in live.get("candidates", [])
                   if item.get("runtime_id") == cached.runtime_id
                   and item.get("name") == cached.name
                   and item.get("control_type") == cached.control_type]
        if len(matches) != 1:
            raise RuntimeError("Target semantic identity changed or became ambiguous; discover targets again.")
        current = matches[0]
        if (current.get("box") != cached.box or current.get("is_offscreen", True)
                or not current.get("is_enabled", False)):
            raise RuntimeError("Target moved or is no longer actionable; inspect a fresh frame and targets.")

    return cached


def clear_target_cache(hwnd: Optional[int] = None) -> None:
    """Clear cached target candidates from memory and disk."""
    try:
        cache_dir = _get_target_cache_dir()
    except OSError:
        cache_dir = None
    if hwnd is None:
        _TARGET_CACHE.clear()
        if cache_dir is not None and cache_dir.exists():
            for p in cache_dir.glob("*.json"):
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
    else:
        _TARGET_CACHE.pop(hwnd, None)
        if cache_dir is not None:
            try:
                (cache_dir / f"{hwnd}.json").unlink(missing_ok=True)
            except OSError:
                pass
