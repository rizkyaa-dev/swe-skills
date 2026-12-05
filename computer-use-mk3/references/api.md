# Windows Computer Use API Reference

## CLI Reference

`scripts/computer_use.py` provides command-line automation commands. Run using:
```powershell
cmd /d /c python "<skill_dir>\scripts\computer_use.py" <subcommand> [flags]
```

Exit codes: `0` success, `1` operational error (reason printed to stderr), `2` invalid arguments.

### `apps find` and `launch`

Read [applications.md](applications.md) for metadata-first discovery, supported targets, status/JSON contracts and identity guards. `apps find --name <name> --json` is read-only; `launch (--name <exact-name> | --exe <path>) --wait-window --timeout 15 --json` attaches or starts a verified local Win32 app. Without `--wait-window`, successful spawn reports `process_started`, not a verified open window. Do not use screen icon matching as the default lookup path.

### Optional identity guards

Window-selecting commands accept `--expect-pid <int>`, `--expect-exe <path>` and `--expect-created <float>`. These are checked against current window ownership; executable matching uses filesystem identity and creation time guards process-instance reuse. Pair them with the HWND returned by launch/list. Legacy title/proc substring behavior is preserved.

### `record start|status|stop|mark`

Short detached Windows.Graphics.Capture recordings encoded as VP9/WebM. Defaults: 24 fps, CRF 28, no audio, 30-second maximum duration. See [recording.md](recording.md) for lifecycle, dependencies, flags, and verification. The global `--record-session <absolute .recording.json path>` option before an action subcommand attaches action timing without recording raw typed text.
For a single action, prefer global `--video-out <path.webm>` before the action; capture and finalization finish before that CLI invocation returns. Additional global flags: `--video-fps`, `--video-crf`, `--video-duration`, `--video-tail`.

---

### `list`
Lists visible top-level interactive windows on the active user desktop.

- `--json`: Output full structured JSON list containing `hwnd`, `title`, `class`, `proc`, `pid`, `exe_path`, `create_time`, `identity_errors`, `owner_hwnd`, `rect`, `size`, `minimized`, and `cloaked`. Unavailable metadata is null/unknown with an error reason; it is not verified identity.
- `--all`: Include cloaked windows (suspended UWP frames, other virtual desktops).

```powershell
cmd /d /c python scripts\computer_use.py list --json
```

---

### `activate`
Brings a window to the foreground, restores minimized windows, and verifies that the window actually gained focus. The first attempt injects no input; a last-resort Alt tap may affect menus. Activation does not deliberately inject mouse motion. Capture again after focus or geometry changes.

- `--hwnd <int>`: Target window HWND.
- `--title <str>`: Case-insensitive substring match against window title.
- `--proc <str>`: Case-insensitive substring match against process name.
- `--maximize`: Maximizes window instead of restoring normal size.

Raises an error if multiple windows match (ambiguity prevention) or if Windows refuses foreground assignment.

```powershell
cmd /d /c python scripts\computer_use.py activate --proc firefox --maximize
```

---

### `screenshot`
Captures an isolated window or full multi-monitor desktop.

- `--hwnd <int>`: Target window HWND for isolated capture.
- `--title <str>`: Target window title substring.
- `--proc <str>`: Target process name substring.
- `--full`: Capture entire multi-monitor desktop instead of an isolated window.
- `--out <path>`: Required output path for the PNG image.
- `--timeout <seconds>`: Isolated capture deadline; default 5 seconds, maximum 60.

```powershell
# Isolated window capture (PW_RENDERFULLCONTENT cropped to DWM bounds)
cmd /d /c python scripts\computer_use.py screenshot --proc firefox --out "C:\path\to\window.png"

# Full desktop capture
cmd /d /c python scripts\computer_use.py screenshot --full --out "C:\path\to\screen.png"
```

---

### `click`
Sends mouse click event with hardware-true absolute coordinates (`MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK`). Validates that the coordinate is physically within and not occluded by another window.

- `--x <int>`: X coordinate.
- `--y <int>`: Y coordinate.
- `--hwnd <int>`: Window HWND when targeting a window or using relative coordinates.
- `--relative`: Treat `--x` and `--y` as window-relative (matching pixel coordinates of an isolated screenshot).
- `--button {left,right,middle}`: Mouse button to click (default: `left`).
- `--double`: Perform double-click.
- `--hold <float>`: Duration to hold button down in seconds (default: `0.05`).

```powershell
cmd /d /c python scripts\computer_use.py click --x 100 --y 150 --hwnd 1376310 --relative
cmd /d /c python scripts\computer_use.py click --x 100 --y 150 --hwnd 1376310 --relative --button right
cmd /d /c python scripts\computer_use.py click --x 100 --y 150 --hwnd 1376310 --relative --double
cmd /d /c python scripts\computer_use.py click --x 100 --y 150 --hwnd 1376310 --relative --hold 0.5
```

---

### `click-box`

Click the center of a control rectangle measured in a fresh isolated screenshot.
If the viewer scales screenshots, produce a coordinate-labeled copy with
`python "<skill_dir>\scripts\annotate_screenshot.py" --image "before.png" --out "grid.png"`
and inspect that image. The grid uses original screenshot pixels and does not
change the original. Optional `--spacing` sets the interval in pixels.
Provide `--hwnd` and the identity guards, then `--box LEFT TOP RIGHT BOTTOM`;
right and bottom are exclusive. The whole nonempty rectangle must fit the current
window. Optional `--button` and `--hold` have the same meanings as `click`. This
checks window identity and bounds, not the semantic identity or focus of a control.
Inspect the fresh result before typing. Example coordinates below are placeholders:

```text
python "<skill_dir>\scripts\computer_use.py" click-box --hwnd <HWND> --expect-pid <PID> --expect-exe "<EXE_PATH>" --expect-created <CREATE_TIME> --box 100 200 500 250
```

---

### `targets`
Discovers semantic controls in a window using standard Windows UI Automation (.NET).
Returns candidate controls with stable IDs (`target-1`, `target-2`, ...), semantic names,
control types (Button, Edit, TabItem, Hyperlink, ComboBox, etc.), window-relative bounding boxes,
and parent context.

- `--hwnd <int>`: Target window HWND.
- `--query <str>`: Target name or regex pattern to search for.
- `--exact`: Require exact match for name rather than substring/regex.
- `--type <str>`: Filter by UIA ControlType name (Button, Edit, TabItem, Hyperlink, ComboBox, etc.).
- `--frame <str>`: Verified screenshot path to bind target coordinates against.
- `--offscreen`: Include controls marked offscreen (default: false).
- `--max <int>`: Maximum candidates to return (default: 50).
- `--json`: Output result as structured JSON.

```powershell
python scripts\computer_use.py targets --hwnd 329272 --frame "shots\current.png" --query "Search" --json
```

---

### `click-target`
Clicks the center of a semantic control discovered by `targets` by its candidate ID.
Derives coordinates internally from the candidate's bounding box, verifies window geometry has not diverged,
and enforces observation and frame integrity contracts.

- `--hwnd <int>`: Target window HWND.
- `--target-id <str>`: Candidate ID returned by `targets` (e.g. `target-1`).
- `--frame <str>`: Verified screenshot path to validate against.
- `--preview <str>`: Output path to save an annotated screenshot showing the target box.
- `--after-screenshot <str>`: Path to capture post-action screenshot.
- `--button {left,right,middle}`: Mouse button to click (default: `left`).
- `--hold <float>`: Hold duration in seconds (default: 0.05).
- `--json`: Output result as JSON.

```powershell
python scripts\computer_use.py click-target --hwnd 329272 --target-id target-6 --frame "shots\current.png" --after-screenshot "shots\after.png" --json
```

---

### `move`
Moves the mouse cursor to the specified coordinates without clicking (hover / pointer trajectory) using hardware-true absolute coordinates.

`move` does not activate the window. Establish the application's required focus/start state explicitly. Returned coordinates verify the intended pointer endpoint, not that the application accepted the trajectory. For motion-sensitive tasks, inspect the visible result and any failure counters.

- `--x <int>`: Target X coordinate.
- `--y <int>`: Target Y coordinate.
- `--hwnd <int>`: Target window HWND.
- `--relative`: Treat `--x` and `--y` as window-relative.
- `--steps <int>`: Number of intermediate interpolation steps from current position (default: `1`).

```powershell
cmd /d /c python scripts\computer_use.py move --hwnd 1376310 --relative --x 200 --y 200
cmd /d /c python scripts\computer_use.py move --hwnd 1376310 --relative --x 200 --y 200 --steps 10
```

---

### `drag`
Performs a smooth mouse drag-and-drop between two coordinates. Supports left/right/middle buttons and holding the button down at the destination before releasing.

- `--x1 <int>`: Start X coordinate.
- `--y1 <int>`: Start Y coordinate.
- `--x2 <int>`: End X coordinate.
- `--y2 <int>`: End Y coordinate.
- `--hwnd <int>`: Target window HWND.
- `--relative`: Treat coordinates as window-relative.
- `--steps <int>`: Number of intermediate interpolation steps (default: 15).
- `--duration <float>`: Duration in seconds (default: 0.3).
- `--button {left,right,middle}`: Mouse button to drag with (default: `left`).
- `--hold <float>`: Duration in seconds to keep button held at destination with active heartbeat events before releasing (default: `0.0`).

```powershell
cmd /d /c python scripts\computer_use.py drag --hwnd 1376310 --relative --x1 100 --y1 100 --x2 250 --y2 250
cmd /d /c python scripts\computer_use.py drag --hwnd 1376310 --relative --x1 100 --y1 100 --x2 250 --y2 250 --button left --hold 0.4
```

---

### `type`
Types text into the active focused control. Does not print raw text to stdout/logs to avoid leaking sensitive credentials or inputs.

- `--hwnd <int>` / `--title <str>` / `--proc <str>`: Optional target window selector (activates target first).
- `--text <str>`: String to type.
- `--method {unicode,paste}`:
  - `unicode` (default): One Unicode character at a time, rechecking target focus with a 50 ms settling interval. Layout-independent, leaves clipboard untouched.
  - `paste`: Verifies clipboard payload, sends `Ctrl+V`, and restores previous plain text while its payload remains unchanged; newer external clipboard contents are preserved.
- `--clobber-clipboard`: In `paste` mode, allows proceeding even if clipboard previously contained non-text data (e.g. image/files).

```powershell
cmd /d /c python scripts\computer_use.py type --hwnd 1376310 --text "Hello World"
cmd /d /c python scripts\computer_use.py type --hwnd 1376310 --text "https://example.com" --method paste
```

---

### `hotkey`
Sends a keyboard shortcut sequence. Presses keys in forward order and releases in reverse. Releases all keys even if interrupted.

- `--hwnd <int>` / `--title <str>` / `--proc <str>`: Optional target window selector (activates target first).
- `--keys <str>`: `+`-separated key names (e.g. `ctrl+t`, `ctrl+v`, `escape`, `enter`, `pagedown`, `alt+d`, `f5`).

```powershell
cmd /d /c python scripts\computer_use.py hotkey --hwnd 1376310 --keys "ctrl+t"
cmd /d /c python scripts\computer_use.py hotkey --keys "escape"
```

---

### `scroll`
Scrolls target window without clicking.

- `--hwnd <int>` / `--title <str>` / `--proc <str>`: Target window selector.
- `--direction {down,up}`: Scroll direction (default: `down`).
- `--steps <int>`: Number of scroll cycles (default: `5`).
- `--delta <int>`: Wheel delta per cycle (default: `600`, 120 = 1 notch).
- `--delay <float>`: Seconds delay between scroll cycles (default: `1.2`).
- `--mode {wheel,keys}`:
  - `wheel` (default): Hovers cursor over target center (or `--x`, `--y`) and dispatches mouse wheel events.
  - `keys`: Activates target and sends Page Down / Page Up key events.
- `--x <int>`, `--y <int>`: Window-relative hover coordinates for `wheel` mode.

```powershell
cmd /d /c python scripts\computer_use.py scroll --proc firefox --steps 6 --direction down
cmd /d /c python scripts\computer_use.py scroll --proc firefox --mode keys --steps 3
```

---

### `resize`
Moves and resizes a window so its **visible (DWM) frame** matches the requested geometry.

- `--hwnd <int>` / `--title <str>` / `--proc <str>`: Target selector.
- `--x`, `--y`, `--width`, `--height` (int, required): Visible-frame geometry in screen pixels.

```powershell
cmd /d /c python scripts\computer_use.py resize --proc firefox --x 100 --y 80 --width 1280 --height 800
```

---

## Python Module Reference (`scripts.computer_use`)

For custom or repetitive UI scripts, use `TargetSession`, `Step`, `Observation`,
`Outcome`, `WorkflowRunner` and `wait_until` from this facade. Read
[workflows.md](workflows.md) for their signatures, retry evidence and limits.
The functions below remain low-level compatibility APIs: their HWND guards do
not automatically retain a PID, executable or process creation-time expectation.

The CLI activates an explicitly selected window before `hotkey` and `type`. Their Python API functions validate the current foreground instead; call `activate_window(hwnd)` explicitly when needed. Passing `hwnd` is a delivery guard, not an activation request. Observe state after focus changes before typing or resuming an action.

The facade also exports `find_apps(name, **kwargs)` (internal candidate objects; `app_discovery.public_discovery` provides safe JSON) and `launch_app(name=None, exe=None, wait_window=True, timeout=15.0)`. Application launch errors expose a structured `AppLaunchError.result`. See the application reference before using them.

```python
def ensure_desktop() -> str:
    """Synchronizes calling thread to interactive input desktop (WinSta0\\Default).
    Raises RuntimeError if interactive desktop cannot be bound."""

def list_windows(include_cloaked: bool = False) -> list[dict]:
    """Returns list of visible interactive top-level windows with geometry metadata."""

def find_windows(hwnd: int = None, title: str = None, proc: str = None, include_cloaked: bool = False) -> list[dict]:
    """Returns all windows matching the given selectors."""

def find_window(hwnd: int = None, title: str = None, proc: str = None) -> dict | None:
    """Finds single matching window dictionary. Raises AmbiguousWindowError on multiple matches."""

def require_window(hwnd: int = None, title: str = None, proc: str = None) -> dict:
    """Finds single matching window dictionary. Raises WindowNotFoundError if none found."""

def activate_window(hwnd: int, maximize: bool = False) -> None:
    """Bypasses foreground lock, restores minimized window, and verifies foreground state."""

def capture_window_isolated(hwnd: int, out_path: str, timeout: float = 5.0) -> bool:
    """Bounds PrintWindow in a child process; output is cropped to DWM bounds."""

def capture_screen(out_path: str) -> tuple[int, int]:
    """Captures all monitors. Returns (origin_x, origin_y) of virtual screen."""

def move_coords(x: int, y: int, hwnd: int = None, relative: bool = False, steps: int = 1) -> tuple[int, int]:
    """Moves cursor to (x, y) with hardware-true absolute coordinates without clicking."""

def click_coords(x: int, y: int, hwnd: int = None, relative: bool = False,
                 button: str = "left", double: bool = False, hold: float = 0.05) -> tuple[int, int]:
    """Clicks coordinates with hardware-true absolute coordinates. Supports button='left'|'right'|'middle', double=True, and hold duration."""

def drag_coords(x1: int, y1: int, x2: int, y2: int, hwnd: int = None, relative: bool = False,
                steps: int = 15, duration: float = 0.3,
                button: str = "left", hold: float = 0.0) -> tuple[tuple[int, int], tuple[int, int]]:
    """Drags from (x1, y1) to (x2, y2) with specified button held over interpolated steps, optionally holding at destination."""

def scroll_viewport(hwnd: int = None, steps: int = 5, delta: int = 600, direction: str = "down",
                    delay: float = 1.2, mode: str = "wheel", at: tuple[int, int] = None) -> None:
    """Scrolls view via mouse wheel or page keys without destructive clicks."""

def send_hotkey(hotkey_str: str, hwnd: int = None) -> None:
    """Presses hotkey sequence in forward order and releases in reverse order."""

def type_text(text: str, method: str = "unicode", allow_clobber: bool = False, hwnd: int = None) -> None:
    """Types text via SendInput Unicode events or clipboard paste (with clipboard restoration)."""

def resize_window(hwnd: int, x: int, y: int, width: int, height: int) -> tuple[int, int, int, int]:
    """Resizes window visible frame to exact screen coordinates."""
```
