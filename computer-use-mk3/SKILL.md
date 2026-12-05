---
name: computer-use-mk3
description: Find and operate installed Windows desktop applications with verified window identities, guarded Python sessions, bounded workflows, screenshots, and short recordings. Use for native Windows UI automation, including repetitive tasks with observable outcomes.
---

# Windows Computer Use MK3

Control Windows applications through `scripts/computer_use.py`. Use the CLI for individual actions and `TargetSession` with `WorkflowRunner` for repetitive Python workflows. Existing low-level functions remain available for compatibility; custom workflows should use the guarded session.

Use the default Unicode typing method for ordinary text and URLs. If paste
reports an external clipboard change, do not retry paste: inspect the UI and
use Unicode if appropriate. Never use `--clobber-clipboard` unless the user
specifically authorizes discarding the current clipboard contents; permission to
perform a browsing task does not authorize that loss.

For a normal UI task, use the documented CLI and screenshots. Do not open or
probe the skill's `.py` implementation to diagnose a missing click or text;
source inspection is only for a user-requested implementation/debugging task.
If the screenshot shows no focused field, do not type. Re-observe and click the
center of the field; verify its focus indicator in a new screenshot first. To
measure a field, run `python "<skill_dir>\scripts\annotate_screenshot.py" --image
"<CURRENT_SCREENSHOT>" --out "grid.png"`, then inspect `grid.png`. To zoom into a fine control, pass `--box <LEFT> <TOP> <RIGHT> <BOTTOM>` (and optionally `--spacing 25` or `50`) to `annotate_screenshot.py`; it crops the region while preserving true window-relative coordinate labels directly on the grid lines. Never write ad-hoc Python slicing scripts or brightness heuristics to locate controls; use `--box` for an instant, offset-preserving zoomed grid. Its labels
give original screenshot-pixel coordinates, even if the image viewer resizes it.
For reliable control interaction, prefer semantic target discovery over guessed coordinates.
Run `targets --hwnd <HWND> --frame "<CURRENT_SCREENSHOT>" --query "<NAME_SUBSTRING>" --json` to discover candidate controls via Windows UI Automation. It exposes structured candidate IDs, control types (Button, Edit, TabItem, etc.), window-relative bounding boxes, and parent contexts. Use the CLI's documented substring query; do not invent regex flags or pass a regex as a literal substring. Disambiguate multiple matches by their semantic role, context, and the inspected screenshot, then click using `click-target --hwnd <HWND> --target-id <TARGET_ID> --frame "<CURRENT_SCREENSHOT>" --after-screenshot "<TASK_ARTIFACT_DIR>\after.png" --json`. The click command's `--preview` records evidence but does not pause before input. To inspect a marker first, run `annotate_screenshot.py` with the candidate's `--mark-box LEFT TOP RIGHT BOTTOM` as a separate command, inspect that image, then execute the selected target ID.

When semantic targets are unavailable (such as pure canvas games or non-standard custom controls), fall back to visual targeting via `annotate_screenshot.py --box <LEFT> <TOP> <RIGHT> <BOTTOM>` and `click-box --hwnd <HWND> --frame "<CURRENT_SCREENSHOT>" --box <LEFT> <TOP> <RIGHT> <BOTTOM>` with identity guards. Never estimate coordinates as `0..1000` proportions of image width/height; trace the grid lines directly to their printed integer pixel labels. You can also pass `--after-screenshot "shots\after.png"` to capture post-action UI observation while preserving any input delivery failure.
See [api.md](references/api.md#targets) and [api.md](references/api.md#click-target).

For a dependent action, inspect the post-action image for the expected field, focus, text, or page state, or use an explicit supported observer that proves that state. Saving an image alone does not establish readiness or success. When locating a control below the fold, scroll one small step (roughly a quarter of the current viewport height), capture and inspect the new viewport, then query the target again. Avoid multiple large wheel steps followed by a larger reversal: they can overshoot the target into unrelated comments or recommendations. Offscreen matches cannot establish a visible target. After two unsuccessful observations, reassess the viewport and target context instead of dumping unrelated UI trees or writing ad-hoc PowerShell probes for an ordinary task. Keep screenshots, target snapshots, logs, and temporary scripts in the task artifact directory, using absolute paths outside the installed skill directory.
Never use a stale screenshot or a box that includes unrelated controls. Verify
the focus indicator after the click before typing (allow a brief `0.3–0.5s` settle pause before capturing dynamic web/SPA controls such as expandable search bars or tabs).

## Read only the relevant route

| Task | Read before proceeding |
| --- | --- |
| Open, run, or show an application | Application discovery and launch below, then [applications.md](references/applications.md) |
| Ordinary window, screenshot, mouse, or keyboard operations | This workflow, then the relevant command in [api.md](references/api.md) |
| Repetitive tasks, custom Python scripts, waiting, retries or cancellation | [workflows.md](references/workflows.md) before writing the script |
| Recording motion or transient behavior | [recording.md](references/recording.md), including runner/job limitations and verification |
| Coordinate, occlusion, focus, desktop, or screenshot problems | The matching section of [guidance.md](references/guidance.md) |
| Sensitive or potentially destructive UI action | [confirmations.md](references/confirmations.md) |
| Debugging or changing the implementation | [development.md](references/development.md), relevant callers, and corresponding tests |

When changing code, verify the current source and trace dependencies across modules as needed; the router narrows the starting point, not the investigation.

## Application discovery and launch

For requests such as "open Laragon", resolve the installed application's launch specification before searching the screen. `list --json` lists existing windows; an absent window does not mean the application is not installed. `--all` adds cloaked windows, not installed applications.

Use `apps find --name "Laragon" --json` for read-only discovery, then `launch --name "Laragon" --wait-window --timeout 15 --json`. Discovery reads Start Menu/Desktop shortcuts, App Paths and bounded executable-path hints. An explicit user-provided executable can be opened with `launch --exe "C:\laragon\laragon.exe" --wait-window --json`. The launcher attaches an existing matching window or starts one verified executable; it does not select applications by icon resemblance, taskbar position or title substring.

Only a valid exact-name candidate may launch automatically. Suggestions, conflicting shortcut targets, unreadable identity, incomplete discovery and multiple launch specifications require resolution; do not choose the first candidate or click another application as a guess. Resolve ambiguity with the actual candidate/path or ask a concise clarification. Never substitute a different app.

`window_verified` confirms process/window identity, not visual readiness. Inspect an isolated screenshot of the returned HWND before claiming the app is visibly open/ready. An initial dialog means the application is open with that dialog; report it accurately. `process_started` or `process_started_no_window` cannot establish that a window is open. Opening Laragon does not additionally request `Start All`, terminal commands, service changes or license purchases.

Retain the returned HWND, PID, `exe_path` and `create_time`. Use `--expect-pid`, `--expect-exe` and `--expect-created` on subsequent targeted commands to reject stale/reused windows. Refresh after activation/geometry/modal changes. Read the application reference for errors, supported target types and identity-guard examples. Do not start with a desktop screenshot merely to discover an installed app; screen inspection remains appropriate when the user asks to inspect the screen or when checking the identified target's UI.

## Observe → Act → Verify

**Human verification is a stop condition.** If any page or dialog asks to verify
that the visitor is human, presents a CAPTCHA, or requires another anti-bot
challenge, stop before interacting with it. This includes a single button or
checkbox labelled "Verify you are human", even when no puzzle is visible. Do
not click it, press Enter on it, solve it, or use an alternate path to bypass it.
Report the blocked task and ask the user to complete the verification manually;
resume only after the user confirms and a fresh observation shows it is cleared.
This applies to ordinary browsing too, regardless of whether the task otherwise
looks sensitive. Continue independent tasks only when they do not require the
challenge or interfere with the user's manual verification.

1. For opening an app, follow discovery/launch above. For an already-open app, use `list --json` and resolve ambiguous matches with its HWND and process identity. Capture and inspect a baseline before input. Define the visible result and the input-ready state that establish success. Prefer the identified UI or an appropriate supported API; consult the app's help or task-relevant documentation when rules are unclear, without an arbitrary query limit.
2. Activate only when needed. Activation first tries foreground assignment without injected input; its last-resort Alt tap can affect menus. For hover/trajectory-sensitive UI, inspect the start conditions and choose a safe pointer position before activation. Re-observe after activation or restoring a minimized window.
3. Execute actions against the verified target. Window-relative coordinates match isolated screenshot pixels. Use a labeled calibration overlay when dense canvas layouts justify it; a simple control may only need a fresh screenshot. When cropping to locate a control, follow "Locating a control by crop" in [guidance.md](references/guidance.md) (one wide gridded crop, confirm by the control's own text, widen on miss). Re-observe after focus, geometry, dialogs or internal page layout change. A fixed delay or an old screenshot does not establish readiness.
4. Verify application results, not merely input delivery. For stable repetitive flows, use bounded steps with explicit prerequisites, outcome observations, readiness, time/step limits and cancellation. Initial successful actions validate those cases only. Stop for unexpected dialogs, changed layouts, lost identity/focus, contradictory evidence or unresolved outcomes. Batch only the parts whose states can be checked reliably; use shorter checkpoints elsewhere. See the workflow reference for executable helpers.

For a search or form input, wait until the layout has settled, click near the
center of the visible field (away from its border and icons), then inspect a
fresh screenshot for the focus indicator or caret before typing. Inspect another
fresh screenshot for the entered value before pressing Enter or submitting.
If focus or text is missing, or the result is unchanged,
run `list --json` first to check foreground focus and any owned popup/bubble (`owner_hwnd == <HWND>`, e.g. Chrome's `"Restore pages?"`, which isolated `PrintWindow` captures omit). If an owned popup blocks focus, dismiss it via its own HWND and `activate` the main HWND before retrying. Never discard visually confirmed zoomed coordinates for unverified guesses; make at most one corrected attempt. An exit code for `type` only confirms input delivery.

Do not investigate the skill's internal source or call backend internals for an
ordinary UI mismatch: use the documented CLI and a fresh screenshot. If there
is still no progress after a corrected attempt, stop and report the observed
state rather than repeating unchanged actions or source investigations.

Consult the confirmation reference before sensitive state changes and retain authorization already given within the same scope. Recording evidence does not authorize additional actions. An input exception can follow partial delivery: inspect first. Retries default to off and require explicit retry safety plus fresh evidence that the action was not applied and the UI is ready. Unknown or already-applied outcomes must not be replayed.

After a window closes or reopens, refresh the inventory and verify the new PID/window identity; discard old coordinates and HWND assumptions. Read [guidance.md](references/guidance.md#5-recovery-procedures) for targeted recovery. Do not keep retrying an unchanged failure or reset progress without checking what the current UI permits.

## Invocation

Replace `<skill_dir>` with the absolute skill directory, currently `C:\Users\kikid\.gemini\config\skills\computer-use-mk3`. Prefer direct Python executable invocation; use the current shell's literal-path quoting when a shell is needed.

```text
python "<skill_dir>\scripts\computer_use.py" apps find --name "Laragon" --json
python "<skill_dir>\scripts\computer_use.py" launch --name "Laragon" --wait-window --json
python "<skill_dir>\scripts\computer_use.py" list --json
python "<skill_dir>\scripts\computer_use.py" screenshot --hwnd <HWND> --expect-pid <PID> --expect-exe "<EXE_PATH>" --expect-created <CREATE_TIME> --out "shots\before.png"
python "<skill_dir>\scripts\computer_use.py" click --hwnd <HWND> --expect-pid <PID> --expect-exe "<EXE_PATH>" --expect-created <CREATE_TIME> --relative --x 120 --y 45
python "<skill_dir>\scripts\computer_use.py" screenshot --hwnd <HWND> --expect-pid <PID> --expect-exe "<EXE_PATH>" --expect-created <CREATE_TIME> --out "shots\after.png"
```

Placeholders above must come from the verified result; inspect `before.png` before clicking. Read [api.md](references/api.md) for individual commands and [workflows.md](references/workflows.md) for guarded Python signatures. HTML5 `<canvas>`/WebGL surfaces may ignore Unicode `type`; see [guidance.md](references/guidance.md#4-input-injection--avoiding-traps). Use `--help` for current CLI syntax. Exit codes: `0` success, `1` operational failure, `2` usage error. Text contents are omitted from CLI action logs.

## Screenshots and video

Isolated screenshots capture one window with a bounded `PrintWindow` worker. `screenshot --full` captures all monitors. Video records one explicitly targeted window through Windows Graphics Capture; it has no full-desktop mode or audio.

Use video when requested, when motion matters (drag/drop, drawing, sliders), or to diagnose transient behavior. Ordinary static actions need screenshots. Recording defaults: VP9/WebM, 24 fps, CRF 28, initial window dimensions, and a 30-second limit.

Read the recording reference before use. For one action in a command runner, prefer global `--video-out` before the subcommand:

```text
python "<skill_dir>\scripts\computer_use.py" --video-out "shots\drag.webm" drag --hwnd 123 --relative --x1 100 --y1 100 --x2 250 --y2 250
```

For several actions, start a session, await `status: "recording"`, verify worker survival in the actual runner, and stop it even when an action fails. Runners that forbid Windows job breakaway cannot support the detached CLI mode; use the documented owned-session approach. Inspect metadata and decoded frames, together with baseline/final screenshots, before claiming verification.

For multiple images, generate filename-labeled contact sheets with at most 12 thumbnails, or at most 6 for text/fine details. Preserve aspect ratios and split further when unclear. Inspect every thumbnail for an overview; open uncertain originals. For implementation verification, inspect every relevant original and crop/zoom detailed regions as needed. Tag findings with filenames, distinguish observations from inferences, declare illegible details, and state thumbnail-only versus original inspection. Report image-access failures without claiming visual confirmation.

