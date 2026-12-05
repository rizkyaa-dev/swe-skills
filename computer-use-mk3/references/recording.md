# Short Windows recordings

## Dependencies

Use the same Python interpreter as `computer_use.py`. Recording additionally needs `windows-capture==2.0.1` and FFmpeg on PATH with `libvpx-vp9` support. Install the Python dependency with:

```powershell
cmd /d /c python -m pip install -r "<skill_dir>\scripts\requirements-recording.txt"
```

Capture uses Windows.Graphics.Capture with an explicit HWND, so duplicate or changing titles cannot redirect recording.

## One action in a command runner

Prefer the global `--video-out` option when recording one action from an agent's command runner. It starts capture, performs the action, waits for a short tail, and finalizes the video before returning. Action failure still preserves and finalizes its video; the CLI returns a nonzero exit code.

```powershell
cmd /d /c python "<skill_dir>\scripts\computer_use.py" --video-out "C:\path\drag.webm" drag --hwnd <HWND> --relative --x1 120 --y1 260 --x2 570 --y2 310 --duration 1.5 --steps 60
```

Global settings, placed before the action: `--video-fps 24`, `--video-crf 28`, `--video-duration 30`, `--video-tail 0.5`. Capture a baseline and final screenshot separately. The final JSON is wrapped in `{"recording": ...}` after the action output; inspect its status and stop reason.
Choose a duration longer than the action and its tail. Early completion (duration limit, minimize, close, resize) causes a nonzero one-action result if the action otherwise succeeded, so incomplete coverage cannot silently pass.

For multiple separate actions, `record start` creates a detached worker and requests breakaway from the runner's Windows Job Object. Some runners prohibit breakaway or still clean up descendants. In that case start reports an actionable error, or status detects the dead worker. Use the one-action flow instead. Membership in another outer Job Object alone does not mean detachment failed; check worker survival after the start command returns.

## Multiple-action workflow

1. Locate the target and inspect a baseline before input when possible. Activate as needed and inspect any focus/geometry change; follow the entrypoint's trajectory-sensitive workflow when relevant.
2. Start recording and wait for the returned `status: "recording"`. This means the first capture frame reached the encoder pipe; inspect final metadata and the decoded file to verify completed encoding.
3. Run the observed action. Attach its timestamps with the global `--record-session` option **before** the action subcommand.
4. Stop recording even when the action fails. Capture and inspect the final screenshot.
5. Inspect status, frame counts, duration, event log, and representative decoded frames. For a transient problem, inspect additional frames around the action timestamps.

```powershell
cmd /d /c python "<skill_dir>\scripts\computer_use.py" record start --hwnd <HWND> --out "C:\path\drag.webm"
cmd /d /c python "<skill_dir>\scripts\computer_use.py" --record-session "C:\path\drag.recording.json" drag --hwnd <HWND> --relative --x1 120 --y1 260 --x2 570 --y2 310
cmd /d /c python "<skill_dir>\scripts\computer_use.py" record stop --session "C:\path\drag.recording.json"
cmd /d /c python "<skill_dir>\scripts\computer_use.py" record status --session "C:\path\drag.recording.json"
```

`record mark --session <path> --label <label>` adds an explicit event. Event logs contain action kinds, timing, and typed character counts, not raw typed text.

## Configuration and results

`record start` takes `--hwnd`, `--title`, or `--proc`, plus a required `.webm` output. Optional settings:

| Flag | Default | Meaning |
|---|---|---|
| `--fps` | 24 | Output cadence, 1..60 |
| `--crf` | 28 | VP9 quality, 0..63; lower means higher quality |
| `--duration` | 30 | Maximum duration in seconds, up to 600 |
| `--ready-timeout` | 10 | Maximum startup wait |
| `--threads` | 2 | Encoder thread budget, 1..16 |
| `--ffmpeg` | PATH lookup | Explicit FFmpeg executable |
| `--resize-policy` | fit | `fit` letterboxes into the initial fixed canvas; larger frames are downscaled. `stop` ends on a size change |

`record stop --timeout` defaults to 15 seconds. Repeated stop requests are safe. Startup and encoder errors produce actionable CLI errors; existing outputs are never overwritten.

Manifest reads retry only transient `PermissionError` access conflicts, up to 20 attempts with 10 ms between attempts. Persistent access failures, missing files, and invalid JSON remain errors. Once startup has spawned a worker, startup failure or interruption requests stop and cleans up that owned worker and its known children, escalating to termination if necessary. The original error, session path, and any cleanup errors are reported; failure metadata is published when writable. Startup cleanup adds bounded waits beyond `--ready-timeout`. If cleanup itself reports failure, inspect the returned session/log paths before starting another recorder.

Each output has a `.recording.json` state, `.events.jsonl` timeline, and encoder/worker logs. The `.partial.webm` becomes the final `.webm` only after successful finalization. Failed sessions retain partial evidence and error metadata.

The codec canvas stays at the initial dimensions, padded by at most one pixel to even dimensions. Inspect resize events before treating text quality as unchanged. A window recording may omit separate application dialogs and cannot show focus changes to another application; use screenshots of those returned windows or a separate display capture when diagnosing those cases.

Static windows can produce fewer capture updates than 24 per second. The recorder repeats the latest captured frame to preserve time and reports captured, sampled, duplicate, and encoded counts separately. Encoding uses a bounded queue; backpressure is reported as a failure instead of silently dropping frames. Output FPS alone is not proof of 24 unique observations per second.

For playback verification, use `ffprobe -v error -count_frames -show_streams -show_format -of json <video>` and decode representative frames. Confirm VP9, requested FPS, nonzero frame count, expected dimensions, and absence of audio. Check the final screenshot separately for the actual UI outcome.
