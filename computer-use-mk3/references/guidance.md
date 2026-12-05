# Windows Computer Use Guidance

This document defines core runtime behaviors, window targeting workflows, screenshot evaluation principles, and recovery strategies for Windows UI automation.

---

## 1. Runtime Environment & Desktop Management

### Interactive Desktop vs. Sandbox Desktops
Windows manages desktop security through Window Stations and Desktops. Background processes spawned by automated agent harnesses often start in isolated virtual desktops (such as `exebox-...` on `WinSta0`). In this state:
- Calls to `EnumWindows` return 0 user windows.
- Injected inputs (`SendInput`, `mouse_event`, `keybd_event`) do not reach interactive user applications.
- Screen grabs capture a blank or isolated desktop canvas.

**Resolution**: Every worker thread performing UI automation must bind to the interactive desktop:
```python
h_desk = user32.OpenInputDesktop(0, False, 0x01FF)
if h_desk:
    user32.SetThreadDesktop(h_desk)
```
`windows_backend.py` performs this automatically via `ensure_desktop()`, re-exported by the `computer_use.py` facade. If the input desktop is unreachable (workstation locked, elevated UAC prompt on secure desktop, or non-interactive service session), it fails fast with a descriptive error instead of silently operating on a blank desktop.

---

## 2. Window Targeting & Geometry

### Opening an application

Use [applications.md](applications.md): discover a verified launch target and attach/launch it before GUI inspection. Window enumeration alone cannot find an app that is not running. Title/process substring selectors remain useful for narrowing windows, but are not application identity proof. Verify executable ownership and process instance, then inspect the returned target-window screenshot. A click landing inside the selected Explorer/Start window does not prove the icon was the requested app.

### DWM Bounds vs. Window Rect
Using `GetWindowRect` on Windows 10/11 includes invisible dropped-shadow margins (typically 7-8 pixels on borders). 
To obtain true visual pixel boundaries:
```python
dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, byref(rect), sizeof(rect))
```

### Foreground Activation Pattern
Windows enforces strict foreground lock rules (`LockSetForegroundWindow`). Standard `SetForegroundWindow(hwnd)` calls fail if the calling thread does not own input focus.
The activation sequence implemented in `activate_window`:
1. Restore only a minimized window, or maximize if explicitly requested. Return immediately if the target or its owned window already has foreground focus.
2. Attach thread input to the current foreground thread when needed, request `SetForegroundWindow`/`BringWindowToTop` without injecting input, and detach in `finally`.
3. Verify foreground assignment. If Windows refuses, retry using a synthetic Alt tap; release Alt even when input delivery fails, and detach the threads.
4. Verify again or report an actionable error.

Activation never deliberately injects mouse MOVE: zero-distance moves still trigger hover/trajectory handlers. Restoring, focusing, and the Alt fallback may themselves change UI state, so capture the result before relying on previous coordinates. For trajectory-sensitive UI, inspect its visible start condition and preposition the pointer safely when appropriate; activation is not proof that tracking has started cleanly.

### Ambiguity Prevention
When targeting by `--title` or `--proc`, if multiple open windows match the filter, `computer_use.py` will raise `AmbiguousWindowError` listing all candidates rather than guessing and sending inputs to the wrong window. Narrow the query using `--hwnd`.

---

## 3. Screenshot Capture & Visual Inspection

### Isolated Window Capture (`PrintWindow`)
To capture only the target application without desktop taskbars, background windows, or floating overlays:
- Use `PrintWindow(hwnd, mem_dc, PW_RENDERFULLCONTENT=2)`.
- This asks the target application and DWM to paint its complete client and non-client surface into an off-screen memory device context.
- Result: Clean, occlusion-free artifact of the target application.

Pitfalls handled by `capture_window_isolated`:
- **Border offset**: `PrintWindow` paints from the raw `GetWindowRect` origin, which includes the invisible ~8px resize border (negative coords when maximized). The utility sizes the bitmap by `GetWindowRect`, then crops to the DWM frame.
- **Coordinate 1:1 Mapping**: Pixel (0, 0) of the resulting PNG matches `click --hwnd <id> --relative --x 0 --y 0`.
- **DPI virtualization**: Process is set to per-monitor DPI aware (`DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2`) before any geometry call to avoid scaled coordinates on 125%+ displays.
- **Minimized windows**: Minimized windows have no surface; capture fails fast with an actionable error prompting to run `activate` first.
- **Blank surface**: Some hardware-composited apps return all-black surfaces; the utility detects this and raises an error recommending fallback to `activate` + `screenshot --full`.
- **Unresponsive target**: `PrintWindow` runs in a child process with a five-second timeout (configurable with `screenshot --timeout`). A stalled application cannot block the CLI indefinitely. No partial PNG replaces the destination.

### Visual Verification Workflow (Rule 6 Compliance)
- Autonomously capture baseline screenshots before input actions.
- Capture updated screenshots after state changes (navigation, modal toggle, scroll).
- Generate labeled contact sheets when comparing multiple states.
- Inspect original images directly and crop/zoom into regions with text or fine details to confirm actions took effect.
- **Coordinate calibration**: For dense custom layouts, a shared script with labeled control/status markers can reduce duplicated probes. A fresh inspected screenshot may suffice for a simple control. Match the method to uncertainty; avoid a mandatory full-board calibration for every task. `TargetSession.calibrate()` records a screenshot and outer bounds, not semantic control positions.
- **Locating a control by crop**: Read approximate coordinates from the baseline first, then make ONE generous crop (≥80 px margin on every side) with a labeled coordinate grid preserving original window pixels using `python "<skill_dir>\scripts\annotate_screenshot.py" --image "<SHOT>" --box <LEFT> <TOP> <RIGHT> <BOTTOM> --spacing 25 --out "zoom.png"`. Never estimate coordinates as `0..1000` normalized proportions of image dimensions; trace grid lines to their printed pixel labels. Never write ad-hoc Python slicing scripts or brightness heuristics to locate controls. Identify the control by its own visible text/placeholder or icon inside the zoomed crop before clicking; never click coordinates whose zoomed crop shows empty space or unrelated controls. If a crop misses the target, WIDEN or shift it; never narrow around an element that has not been confirmed as the target. Stop after two misses and re-read the baseline. Do not create crops you will not inspect, and do not use unbounded color heuristics to locate controls.
- **Variable-duration animations**: Use `wait_until` or the runner in [workflows.md](workflows.md) to poll for application-specific completion *and* input readiness within a deadline. Use sampled settling where needed; a single sleep or unchanged image does not establish success. Pending work is UNKNOWN, not evidence that an action can be repeated.

---

## 4. Input Injection & Avoiding Traps

### Click Safety & Occlusion Checking
- `click` verifies that the target coordinates are physically within the window and not covered by an overlapping window before dispatching mouse down/up events.
- Mouse button is always released in a `finally` block to prevent stuck mouse drag states.
- Owned dialogs are separate targets: parent coordinates cannot silently click their popup surface. Drag and scroll recheck target usability and occlusion throughout; relative drag coordinates follow a moving window.

### Non-Destructive Navigation
- **Never** perform blind clicks at the geometric center of rich dynamic feeds (e.g. social media feeds, media carousels). Center clicks frequently land on image expanders, links, or video players, triggering lightboxes or navigating away.
- When scrolling:
  - Use `scroll --mode wheel` which hovers the cursor over a safe point (default: window center) without clicking.
  - Or use `scroll --mode keys` to send Page Down / Page Up key events.

### Text Entry
- Default mode (`type --method unicode`) uses `SendInput` with `KEYEVENTF_UNICODE`. It checks foreground and the focused control's root window before each character, with a 50 ms settling interval to limit queued input. This is layout-independent and leaves the clipboard untouched. Enter and Tab remain actual control keys. For large text, paste mode is faster.
- Paste mode (`type --method paste`) verifies its temporary payload and restores previous plain text only while the clipboard still contains its own unchanged payload. It preserves newer external clipboard changes. Non-text formats require explicit clobber permission; rich formatting is not preserved.
- **HTML5 `<canvas>`, WebGL, and custom game engines**: `KEYEVENTF_UNICODE` sends `VK_PACKET` (`wVk=0`), which populates editable controls (`<input>`, `<textarea>`, Win32 Edit) but is commonly ignored by `KeyboardEvent.code`/`keyCode` listeners on `<canvas>`/WebGL engines (e.g., Phaser, PixiJS, Unity) or unfocused `<iframe>` embeds—even when `type` exits `0`. Confirm character entry on the first attempt; if nothing appears, switch immediately to calibrated `click_coords` on on-screen controls or virtual-key `send_hotkey` calls rather than retrying Unicode typing.
- Windows input injection is asynchronous: checks reduce misdirected input but cannot make focus checking and input delivery atomic. Observe partial input after an error before retrying. Hotkey cleanup attempts every pressed-key release and reports failures.

---

## 5. Recovery Procedures

- **Window Not Found or Reopened**: Refresh with `list --json` (`--all` only if investigating cloaked windows). Resolve the intended target again and verify PID, title/process, and new geometry. A stale HWND may be invalid or reused. Capture a fresh baseline; do not replay coordinates from the previous instance. Restart only when appropriate to the user's task and after checking whether the user already reopened it.
- **Occluded or Unfocused Window**: Activate the identified target without maximizing by default, then inspect a new screenshot. Maximize only if the task needs it; geometry changes invalidate prior coordinate assumptions.
- **Unexpected Modal/Lightbox or Owned Popup**: Isolated `PrintWindow` captures omit separate top-level owned popups (`owner_hwnd == target_hwnd`, such as Chrome's `"Restore pages?"` bubble). When a visually confirmed click has no effect, check `list --json` for owned popups or lost focus before changing coordinates. Inspect the popup's own HWND, use its visible Dismiss/Close action, then explicitly `activate` the parent HWND before retrying input (preventing transient child-surface occlusion such as `Chrome Legacy Window`). Do not send repeated Escape blindly: the second press may affect underlying content. Resume an interrupted drag from the object's current visible position, not its old start point.
- **App Clamped Geometry on Resize**: Compare requested vs actual output from `resize`; applications enforcing minimum widths (e.g. browsers) will report actual DWM bounds.
- **Clipped or Inaccessible Controls**: Inspect the visible control boundary, or a reliably identified accessibility/keyboard route if available. Do not click an unnamed control or assume Tab/Space selects the intended action. If recovery needs reopening/resetting, account for lost progress and the task's authorization.
- **Moving Target or Async State**: Re-observe near the next action, wait for the visible readiness condition, and verify after acting. Wheel/drag/click success reports delivery, not application acceptance. Use recording to diagnose collisions or transient changes; distinguish directly visible evidence from an inferred cause.
- **Repeated Failure**: Preserve the current screenshot/error, identify what changed, and retry only with a relevant correction. Stop an unproductive loop when progress requires user input or a change outside the available controls.
