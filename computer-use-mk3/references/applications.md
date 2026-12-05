# Application discovery, launch and identity

Use this route for opening an installed app. GUI screenshots are for checking its window after identifying the application. The CLI supports local Win32 executables and filesystem `.lnk` targets; Store/AUMID, shell-only, scripts and network targets are outside this route.

## Commands

```text
python "<skill_dir>\scripts\computer_use.py" apps find --name "Laragon" --json
python "<skill_dir>\scripts\computer_use.py" launch --name "Laragon" --wait-window --timeout 15 --json
python "<skill_dir>\scripts\computer_use.py" launch --exe "C:\laragon\laragon.exe" --wait-window --timeout 15 --json
```

`apps find` reads per-user/common Start Menu Programs recursively and Desktop shortcuts at the top level, using Known Folder locations. It reads App Paths registry entries in both registry views, checks PATH entries and bounded name-shaped installation hints (system-drive root, Program Files and LocalAppData Programs). It does not scan all drives or Desktop project trees, invoke uninstallers or modify shortcuts. Discovery is limited to five seconds/5000 visited entries; unreadable sources or truncation are reported as incomplete coverage. No result means no supported verified match within these sources, not proof that the app is absent from the machine.

Exact names are case-insensitive. Shortcut-name substring matches are suggestions only. An executable basename or product description must support a name-based candidate's identity; a shortcut named Laragon pointing to a Lenovo Vantage executable is rejected. Explicit `--exe` represents the user's chosen target and need not match an inferred product name. Candidates sharing one filesystem target and the same arguments, working directory and App Paths environment are merged, with all sources retained. Distinct configurations remain separate.

Candidate JSON includes `display_name`, `exe_path`, `sources`, `arguments_present`, `working_directory`, `metadata`, `validation`, `reason`, and `exact_name`. Raw shortcut arguments stay internal because they may contain sensitive values. Top-level discovery JSON includes `status`, `query`, `coverage_complete`, `diagnostics`, `scanned`, and `candidates`. A successful read-only query returns exit 0 even for zero matches or incomplete coverage; inspect its status before launch.

`launch` requires exactly one of `--name` or `--exe`. Name-based launch requires complete discovery and one valid exact match. It revalidates the launch specification before mutation, matches existing processes by executable filesystem identity, and attaches an existing window rather than starting a duplicate. When a shortcut specifies arguments, existing-process arguments must also match. Raw Windows shortcut arguments, working directory and App Paths PATH additions are preserved without shell command interpretation or permanent environment changes.

When the app already runs without a targetable window, launch reports that state and does not spawn a duplicate. A fresh launch with `--wait-window` polls for up to `--timeout` seconds (default 15, maximum 120). Window matching requires executable, PID and process creation time; a newly appearing unrelated app, Explorer title or arbitrary child process does not qualify. A single process's active dialog is preferred; otherwise its unique main window is used. Multiple relevant instances/windows remain ambiguous.

## Status and evidence

| Status | Meaning / next step |
| --- | --- |
| `window_verified` | A matching window was activated and identity rechecked. Inspect its screenshot; `visual_verified` remains false until the agent actually inspects it. |
| `process_started` | Spawn accepted without `--wait-window`. Do not say a window is open. |
| `process_started_no_window` | Existing process has no targetable window, or bounded window wait expired. No duplicate/repeated blind launch. |
| `ambiguous` | Select a specific verified candidate/window, or ask for clarification. |
| `identity_mismatch` | Name disagrees with target metadata, or launch specification changed. Stop, refresh discovery and correct the target. |
| `identity_unavailable` | Required process metadata could not be read. Do not downgrade to title-only matching. |
| `discovery_incomplete` | Selected sources could not be fully inspected. Explain the diagnostic; an explicit verified path may resolve the task. |
| `not_found` / `unsupported` | No valid exact match, missing file or unsupported target type. Do not substitute another app. |
| `launch_failed` / `process_exited` / `operational_error` | Read the diagnostic and correct the specific cause before retrying. |

Launch operational failures return exit 1; argument syntax errors return 2. For `--wait-window`, exit 0 requires `window_verified`. New JSON commands emit one JSON object to stdout for success or operational failure; diagnostics go to stderr. Do not combine discovery/launch with recording flags. Metadata cannot prove application readiness, service state or authorization for further actions.

## Subsequent GUI actions

Use the actual HWND/PID/path/time from the latest verified result, not invented placeholder values:

```text
python "<skill_dir>\scripts\computer_use.py" screenshot --hwnd <HWND> --expect-pid <PID> --expect-exe "<EXE_PATH>" --expect-created <CREATE_TIME> --out "shots\app.png"
```

The same optional guards are available on targeted GUI commands. Keep the original creation-time precision. Refresh `list --json` and resolve the identity again after the app closes/reopens or reports a mismatch. Existing `--title` and `--proc` selectors retain substring behavior for compatibility; use verified HWND plus guards in this workflow. Guards reduce stale-window races but cannot make Windows input atomic.

After activation, inspect new geometry/focus and any dialog. A license reminder belongs to the app's initial UI state; whether dismissing it is authorized depends on the current task and applicable policy. Do not run services, make purchases or change configuration just to open the app.

If capture fails, report the verified identity and the lack of visual confirmation. Follow capture recovery guidance; a desktop screenshot may be a justified fallback for a capture problem, not the initial installed-app lookup.
