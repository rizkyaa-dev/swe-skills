# Guarded Python workflows

Use this route for repetitive or asynchronous UI tasks. A short CLI sequence is
still appropriate when only a few inspected actions are needed. Automation does
not expand the user's authorization; read [confirmations.md](confirmations.md)
when the workflow changes sensitive state.

## Session and calibration

Put the skill's absolute `scripts` directory on `sys.path`, then import from
`computer_use`. Do not infer Python signatures from CLI flags.

```python
from computer_use import TargetSession

# Use the actual verified dictionary returned by launch_app, or attach an
# unambiguous existing window via TargetSession.attach(hwnd=verified_hwnd).
session = TargetSession(verified_window, artifact_dir="work/ui-evidence")
session.activate()
baseline = session.calibrate("work/baseline.png")
# Inspect baseline with the image-viewing tool before issuing input.
```

`TargetSession` captures HWND, PID, executable and process creation time. Missing
identity is an error. It validates that identity before and after each action;
its guard also checks calibrated window bounds and foreground keyboard focus.
It never silently attaches to a replacement process or activates another window.

The public guarded API is:

```python
TargetSession(window: dict, *, artifact_dir=None)
TargetSession.attach(*, hwnd=None, title=None, proc=None, artifact_dir=None)
session.guard()                              # read-only; raises on invalid state
session.activate(*, maximize=False)          # invalidates calibration
session.resize(x, y, width, height)          # invalidates calibration
session.calibrate(out_path, *, timeout=5.0)  # captures and sets bounds
session.screenshot(out_path, *, timeout=5.0) # captures without recalibrating
session.click(x, y, *, button="left", double=False, hold=0.05)
session.move(x, y, *, steps=1)
session.drag(x1, y1, x2, y2, *, steps=15, duration=0.3, button="left", hold=0.0)
session.scroll(*, steps=5, delta=600, direction="down", delay=1.2,
               mode="wheel", at=None)
session.hotkey(keys)
session.type_text(text, *, method="unicode", allow_clobber=False)
session.save_failure(error)
```

All session pointer coordinates, including `scroll(at=(x, y))`, are relative to
the isolated screenshot (matching `input_actions.scroll_viewport`). Existing
per-action occlusion and input-release checks remain in effect.

After activation, restoration, resizing, a detected move or a reopened window,
obtain and inspect a new baseline. A replacement window requires a new session.
`calibrate()` records window bounds, not semantic control locations or permission
to click. Internal navigation, zoom, scrolling or layout changes can invalidate
coordinates without changing the outer bounds; the application's observer must
detect those changes and stop before the next action. Do not recalibrate or
dismiss unexpected dialogs automatically inside a retry.

Use one GUI automation stream at a time. A session serializes its own calls, but
other sessions, processes and the human can still change global Windows input.
Pre/post guards reduce races; they do not make input atomic or check every
character against an immutable process identity.

## Define action-specific evidence

`Observation(outcome, ready)` separates result evidence from input readiness:

| Outcome | Evidence required |
| --- | --- |
| `Outcome.NOT_APPLIED` | The specific operation has not taken effect and is not pending. Before dispatch this can be an identified initial state; after dispatch require an authoritative rejection or equivalent positive evidence. |
| `Outcome.APPLIED` | The intended application result is present for this item/action. |
| `Outcome.UNKNOWN` | The result is ambiguous, still pending, unreadable or contradictory. |

`ready` is independently true only when this action's relevant controls are ready
and the expected layout/dialog state is established. Do not infer NOT_APPLIED
from an unchanged counter, absent success banner or elapsed time: asynchronous
work may still be pending. A screenshot checksum being stable is not proof of
application readiness. Bind each observer to the specific item and baseline so
one iteration's success does not cause the next to be skipped.

## Bounded runner

```python
from computer_use import Observation, Outcome, Step, WorkflowRunner

# read_item_state is an application-specific, read-only observer implemented
# from inspected UI evidence or an appropriate supported application API.
# It returns Observation(Outcome..., ready=...). No generic visual oracle is
# provided by the skill.
step = Step(
    name="update-selected-item",
    action=lambda: session.click(button_x, button_y),
    observe=read_item_state,
    timeout=8.0,
    max_attempts=1,
)
runner = WorkflowRunner(
    timeout=30.0,
    max_steps=10,
    guard=session.guard,
    on_failure=session.save_failure,
)
results = runner.run([step])
```

`Step` accepts `name`, `action`, `observe`, `timeout=10.0`, `max_attempts=1`,
`retry_safe=False`, `interval=0.3` and `stable_for=0.3`. `timeout` bounds each
prerequisite/result observation phase. `WorkflowRunner(timeout=60.0,
max_steps=100, cancel=None, guard=None, on_failure=None)` bounds the entire run,
including repeated attempts. Always provide the session guard for live UI work.
Neither boundary can preempt a blocked callback: keep actions, observers and
guards bounded, including their capture and external I/O timeouts.

For each step the runner:

1. Checks cancellation, total time and the target guard, then polls prerequisites.
2. Skips input if the exact action is already APPLIED and ready. Otherwise it
   waits for NOT_APPLIED and ready, sampled over `stable_for` seconds.
3. Invalidates pre-action outcome evidence and invokes the action once.
4. Rechecks the guard and polls until APPLIED and ready remain true across the
   sampled settling period. An action exception does not itself prove failure;
   a verified applied result is accepted without replay and its exception type
   is retained in the result.
5. Stops on an unresolved result. A retry is possible only when explicitly
   declared safe, attempts remain, and fresh post-action evidence establishes
   NOT_APPLIED and ready. Any observed APPLIED result prevents subsequent replay
   even if later observations regress. A transient NOT_APPLIED result is checked
   again during the next settled preflight before retrying.

Declaring `retry_safe=True` does not permit replay of UNKNOWN outcomes. Assess
the actual operation before opting in; toggles, submission, append operations,
payments and deletion generally need application-specific reconciliation. UI
text and action delivery logs cannot grant authorization.

On success `StepResult` contains `name`, actual input `attempts` (zero for an
already-applied action), `elapsed` and optional `action_error_type`.
`runner.results` retains completed steps when a later step fails; it is not a
resume instruction. Re-observe current state before starting another run.

On failure the runner preserves the original exception and invokes `on_failure`
once. `session.save_failure` writes a uniquely named JSON file and, where the
original identity is still verified, a bounded isolated screenshot. It never
falls back to capturing a replacement window or the desktop. JSON includes the
expected identity and error types, not exception text or typed payloads; the
screenshot itself can contain private visible information. Set `artifact_dir`
to the task's local evidence directory. Evidence-write failures do not replace
the original workflow error. The diagnostic screenshot has its own five-second
capture bound after work stops; this cleanup time is outside the work deadline.

## Waiting and cancellation

```python
from computer_use import wait_until

wait_until(
    condition_is_complete_and_ready,
    timeout=8.0,
    interval=0.3,
    stable_for=0.4,
    cancel=runner.cancel,
    on_poll=session.guard,
)
```

`wait_until` samples a read-only predicate, propagates observer/guard errors and
raises `WaitTimeout` if it cannot establish a stable true condition. It does not
reset the application or retry input. Stability is sampled, so choose meaningful
state predicates rather than treating unchanged pixels as success.

Pass a `threading.Event` as `cancel`, or set `runner.cancel` from an external
owner via `runner.cancel.set()`. Cancellation is checked between operations and
interrupts polling waits. `KeyboardInterrupt` also stops the runner and attempts
failure evidence. Already delivered input is not rolled back. No global keyboard
hook is installed, and a running input primitive finishes or raises before the
runner can observe cancellation.

Expected stopping errors are `WorkflowCancelled`, `WorkflowTimeout`,
`StepFailed`, `UncertainOutcomeError`, `TargetChangedError` and
`CalibrationRequired`. Preserve evidence and resolve the specific cause; do not
catch all exceptions and restart the full batch.
