# Implementation development

Read this only when debugging or changing the skill's implementation.

| Concern | Source | Focused tests |
| --- | --- | --- |
| Installed-app discovery and launch identity | `scripts/app_discovery.py`, `scripts/app_launcher.py` | `scripts/tests/test_apps.py` |
| Public exports and action orchestration | `scripts/computer_use.py` | `scripts/tests/test_lifecycle.py` |
| Verified Python target and calibration | `scripts/target_session.py` | `scripts/tests/test_target_session.py` |
| Workflow and outcome-aware retry | `scripts/workflow.py` | `scripts/tests/test_workflow.py` |
| Windows discovery, activation and capture | `scripts/windows_backend.py` | `scripts/tests/test_capture.py`, target guard in `test_input.py` |
| Mouse, focus and typing | `scripts/input_actions.py` | `scripts/tests/test_input.py` |
| Clipboard preservation | `scripts/clipboard.py` | Clipboard cases in `scripts/tests/test_input.py` |
| Recording | `scripts/recording.py` | `scripts/tests/test_recording.py`, `test_lifecycle.py` |

Dependency direction: facade → target session → input actions/backend; facade →
workflow (standard library only); facade → discovery/launcher or recording →
backend; launcher → discovery → backend; input actions → clipboard → backend.
The backend does not import the facade. Preserve existing public signatures and
CLI behavior. Run relevant regression tests first, then exercise affected real
UI behavior in disposable fixtures. Preserve failure evidence, identify whether
the cause belongs to implementation, harness, or environment, patch the cause,
and rerun the failing scenario plus a different relevant edge case.
