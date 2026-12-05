"""Application identity decisions and launch effects, without launching real software."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app_discovery as discovery
import app_launcher as launcher
import computer_use
import windows_backend as backend


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    folder = tmp_path / "App dengan spasi ü"
    folder.mkdir()
    executable = folder / "laragon.exe"
    executable.write_bytes(b"fixture, never executable")
    monkeypatch.setattr(discovery, "_version_info", lambda _: {"ProductName": "Laragon"})
    return discovery.validate_candidate("Laragon", discovery.AppCandidate("Laragon", str(executable), ["fixture"]))


def providers(monkeypatch, candidates, diagnostics=()):
    def shortcuts(query, budget, messages):
        messages.extend(diagnostics)
        yield from candidates
    monkeypatch.setattr(discovery, "_shortcuts", shortcuts)
    monkeypatch.setattr(discovery, "_registry", lambda *args: iter(()))
    monkeypatch.setattr(discovery, "_path_candidates", lambda *args: iter(()))


def test_shortcut_discovery_works_without_path(candidate, monkeypatch):
    providers(monkeypatch, [candidate])
    result = discovery.find_apps("Laragon")
    assert result["status"] == "found" and result["coverage_complete"]
    assert result["candidates"][0].exe_path == candidate.exe_path


def test_equivalent_sources_merge_but_distinct_installations_are_ambiguous(candidate, tmp_path, monkeypatch):
    duplicate = discovery.AppCandidate("Laragon", candidate.exe_path, ["registry"])
    providers(monkeypatch, [candidate, duplicate])
    result = discovery.find_apps("Laragon")
    assert len(result["candidates"]) == 1
    assert result["candidates"][0].sources == ["fixture", "registry"]
    other = tmp_path / "laragon.exe"
    other.write_bytes(b"second install")
    providers(monkeypatch, [candidate, discovery.AppCandidate("Laragon", str(other), ["other install"])])
    with pytest.raises(launcher.AppLaunchError) as error:
        launcher._select("Laragon", None)
    assert error.value.result["status"] == "ambiguous"


def test_laragon_shortcut_to_vantage_is_rejected_before_spawn(tmp_path, monkeypatch):
    executable = tmp_path / "LenovoVantage.exe"
    executable.write_bytes(b"fixture")
    monkeypatch.setattr(discovery, "_version_info", lambda _: {"ProductName": "Lenovo Vantage"})
    providers(monkeypatch, [discovery.AppCandidate("Laragon", str(executable), ["Laragon.lnk"])])
    spawned = []
    monkeypatch.setattr(launcher, "_spawn", lambda app: spawned.append(app))
    with pytest.raises(launcher.AppLaunchError) as error:
        launcher.launch_app(name="Laragon")
    assert error.value.result["status"] == "identity_mismatch"
    assert spawned == []


def test_suggested_name_does_not_authorize_launch(candidate, monkeypatch):
    candidate.exact_name = False
    providers(monkeypatch, [candidate])
    with pytest.raises(launcher.AppLaunchError) as error:
        launcher._select("Laragon", None)
    assert error.value.result["status"] == "not_found"


def test_incomplete_discovery_does_not_select_first_valid_candidate(candidate, monkeypatch):
    providers(monkeypatch, [candidate], ["Registry access denied"])
    with pytest.raises(launcher.AppLaunchError) as error:
        launcher._select("Laragon", None)
    assert error.value.result["status"] == "discovery_incomplete"


def test_missing_executable_and_non_executable_shortcut_have_distinct_statuses(tmp_path):
    missing = discovery.validate_candidate("App", discovery.AppCandidate("App", str(tmp_path / "app.exe"), ["test"]))
    script = discovery.validate_candidate("App", discovery.AppCandidate("App", str(tmp_path / "app.bat"), ["test"]))
    assert missing.validation == "not_found" and script.validation == "unsupported"


def test_app_name_with_dot_is_not_treated_as_file_extension(tmp_path, monkeypatch):
    executable = tmp_path / "Tool 2.0.exe"
    executable.write_bytes(b"fixture")
    monkeypatch.setattr(discovery, "_version_info", lambda _: {})
    candidate = discovery.validate_candidate("Tool 2.0", discovery.AppCandidate("Tool 2.0", str(executable), ["test"]))
    assert candidate.validation == "valid"


def test_public_metadata_omits_shortcut_tokens(candidate):
    candidate.arguments = '--token "secret-value"'
    public = candidate.public()
    assert public["arguments_present"] and "secret-value" not in json.dumps(public)


@pytest.mark.parametrize("target", [r"\\server\share\app.exe", "relative.exe", ["invalid-registry-value"]])
def test_invalid_or_network_targets_are_rejected_without_file_access(target):
    candidate = discovery.validate_candidate("App", discovery.AppCandidate("App", target, ["test"]))
    assert candidate.validation == "unsupported"


def test_desktop_children_are_not_scanned(tmp_path, monkeypatch):
    (tmp_path / "Project").mkdir()
    (tmp_path / "Project" / "Laragon.lnk").write_bytes(b"fixture")
    monkeypatch.setattr(discovery, "_shortcut_roots", lambda _: [(tmp_path, False)])
    assert list(discovery._shortcuts("Laragon", discovery._Budget(float("inf")), [])) == []


def test_spawn_preserves_windows_arguments_cwd_and_local_environment(candidate, monkeypatch):
    candidate.arguments = '--profile "Folder dengan spasi ü"'
    candidate.environment_path = r"C:\App dependencies"
    captured = {}
    def spawn(command, **kwargs):
        captured.update(command=command, **kwargs)
        return SimpleNamespace(pid=123)
    monkeypatch.setattr(launcher.subprocess, "Popen", spawn)
    before = launcher.os.environ.get("PATH")
    launcher._spawn(candidate)
    assert captured["executable"] == candidate.exe_path and captured["shell"] is False
    assert captured["command"].endswith(candidate.arguments)
    assert captured["cwd"] == candidate.working_directory
    assert captured["env"]["PATH"].startswith(candidate.environment_path + ";")
    assert launcher.os.environ.get("PATH") == before


@pytest.fixture
def launch_environment(candidate, monkeypatch):
    window = {"hwnd": 10, "pid": 20, "create_time": 100.0, "exe_path": candidate.exe_path,
              "proc": "laragon.exe", "title": "Laragon", "owner_hwnd": None}
    spawned = []
    process = SimpleNamespace(pid=20, poll=lambda: None)
    def spawn(app):
        spawned.append(app)
        return process
    monkeypatch.setattr(launcher, "_select", lambda *args: (candidate, None))
    monkeypatch.setattr(launcher, "_running", lambda _: [])
    monkeypatch.setattr(launcher, "_matching_windows", lambda *args: [])
    monkeypatch.setattr(launcher, "_attach", lambda window, _: window)
    monkeypatch.setattr(launcher, "_spawn", spawn)
    monkeypatch.setattr(launcher, "_foreground", lambda: 10)
    return SimpleNamespace(window=window, spawned=spawned, process=process)


def test_existing_window_is_attached_without_spawning(launch_environment, monkeypatch):
    env = launch_environment
    monkeypatch.setattr(launcher, "_matching_windows", lambda *args: [env.window])
    result = launcher.launch_app(name="Laragon")
    assert result["status"] == "window_verified" and result["attached_existing"]
    assert result["visual_verified"] is False and env.spawned == []


def test_existing_process_without_window_is_not_duplicated(launch_environment, monkeypatch):
    env = launch_environment
    monkeypatch.setattr(launcher, "_running", lambda _: [{"pid": 20}])
    with pytest.raises(launcher.AppLaunchError) as error:
        launcher.launch_app(name="Laragon")
    assert error.value.result["status"] == "process_started_no_window" and env.spawned == []


def test_delayed_window_is_verified_after_one_spawn(launch_environment, monkeypatch):
    env = launch_environment
    samples = iter([[], [], [env.window]])
    monkeypatch.setattr(launcher, "_matching_windows", lambda *args: next(samples))
    monkeypatch.setattr(launcher.time, "sleep", lambda _: None)
    result = launcher.launch_app(name="Laragon")
    assert result["status"] == "window_verified" and result["spawned_pid"] == 20
    assert len(env.spawned) == 1


def test_wait_timeout_does_not_mean_success(launch_environment, monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(launcher.time, "monotonic", lambda: clock.now)
    monkeypatch.setattr(launcher.time, "sleep", lambda delay: setattr(clock, "now", clock.now + delay))
    with pytest.raises(launcher.AppLaunchError) as error:
        launcher.launch_app(name="Laragon", timeout=0.4)
    assert error.value.result["status"] == "process_started_no_window"
    assert len(launch_environment.spawned) == 1 and clock.now == pytest.approx(0.4)


def test_process_exit_and_launch_failure_are_reported(launch_environment, monkeypatch):
    launch_environment.process.poll = lambda: 1
    with pytest.raises(launcher.AppLaunchError) as error:
        launcher.launch_app(name="Laragon")
    assert error.value.result["status"] == "process_exited"
    def failure(_):
        raise OSError(5, "fixture launch failure")
    monkeypatch.setattr(launcher, "_spawn", failure)
    with pytest.raises(launcher.AppLaunchError) as error:
        launcher.launch_app(name="Laragon")
    assert error.value.result["status"] == "launch_failed"


def test_explorer_title_and_vantage_process_cannot_be_laragon(candidate, monkeypatch):
    process = {"pid": 20, "exe_path": candidate.exe_path, "create_time": 100.0}
    explorer = {"hwnd": 10, "pid": 30, "proc": "explorer.exe", "exe_path": r"C:\Windows\explorer.exe",
                "title": "laragon - File Explorer"}
    vantage = {"hwnd": 11, "pid": 20, "proc": "LenovoVantage.exe", "exe_path": r"C:\Vantage.exe",
               "title": "Laragon"}
    monkeypatch.setattr(launcher, "list_windows", lambda: [explorer, vantage])
    assert launcher._matching_windows(candidate, [process]) == []


def test_unreadable_window_identity_is_not_accepted(candidate, monkeypatch):
    monkeypatch.setattr(launcher, "list_windows", lambda: [{"pid": 20, "proc": "laragon.exe", "exe_path": None}])
    with pytest.raises(launcher.AppLaunchError) as error:
        launcher._matching_windows(candidate, [])
    assert error.value.result["status"] == "identity_unavailable"


@pytest.mark.parametrize("mutation", [{"pid": 99}, {"create_time": 101.0}, {"exe_path": None}])
def test_identity_guard_rejects_hwnd_pid_reuse_or_unknown_executable(candidate, mutation):
    expected = {"pid": 20, "exe_path": candidate.exe_path, "create_time": 100.0}
    with pytest.raises(RuntimeError, match="identity changed or unavailable|identity changed"):
        backend.assert_window_identity({**expected, **mutation}, **expected)


def test_identity_is_checked_again_after_activation(candidate, monkeypatch):
    window = {"hwnd": 10, "pid": 20, "create_time": 100.0, "exe_path": candidate.exe_path}
    states = iter([window, {**window, "pid": 99}])
    monkeypatch.setattr(launcher, "_window_info", lambda _: next(states))
    monkeypatch.setattr(launcher, "activate_window", lambda _: None)
    with pytest.raises(RuntimeError, match="PID mismatch"):
        launcher._attach(window, candidate)


def test_activation_returns_the_actual_owned_dialog(candidate, monkeypatch):
    window = {"hwnd": 10, "pid": 20, "create_time": 100.0, "exe_path": candidate.exe_path}
    dialog = {**window, "hwnd": 11, "owner_hwnd": 10, "title": "Warning"}
    monkeypatch.setattr(launcher, "_window_info", lambda hwnd: dialog if hwnd == 11 else window)
    monkeypatch.setattr(launcher, "activate_window", lambda _: None)
    monkeypatch.setattr(launcher, "_foreground", lambda: 11)
    assert launcher._attach(window, candidate)["hwnd"] == 11


def test_owned_foreground_dialog_selected_but_distinct_instances_are_ambiguous(monkeypatch):
    windows = [{"hwnd": 10, "pid": 20, "owner_hwnd": None}, {"hwnd": 11, "pid": 20, "owner_hwnd": 10}]
    monkeypatch.setattr(launcher, "_foreground", lambda: 11)
    assert launcher._choose_window(windows)["hwnd"] == 11
    windows[1]["pid"] = 21
    with pytest.raises(launcher.AppLaunchError) as error:
        launcher._choose_window(windows)
    assert error.value.result["status"] == "ambiguous"


def test_changed_launch_specification_is_rejected(candidate, tmp_path, launch_environment, monkeypatch):
    replacement = tmp_path / "other.exe"
    replacement.write_bytes(b"fixture")
    changed = discovery.AppCandidate("Laragon", str(replacement), ["changed"])
    results = iter([(candidate, None), (changed, None)])
    monkeypatch.setattr(launcher, "_select", lambda *args: next(results))
    with pytest.raises(launcher.AppLaunchError) as error:
        launcher.launch_app(name="Laragon")
    assert error.value.result["status"] == "identity_mismatch" and launch_environment.spawned == []


def test_cli_error_is_parseable_json_with_operational_exit(monkeypatch, capsys):
    def failure(**kwargs):
        raise launcher.AppLaunchError("identity_mismatch", "Wrong target")
    monkeypatch.setattr(computer_use, "launch_app", failure)
    assert computer_use.main(["launch", "--name", "Laragon", "--wait-window", "--json"]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out)["status"] == "identity_mismatch" and "Wrong target" in captured.err


def test_cli_success_has_json_only(monkeypatch, capsys):
    monkeypatch.setattr(computer_use, "launch_app", lambda **kwargs: {"status": "window_verified", "visual_verified": False})
    assert computer_use.main(["launch", "--exe", r"C:\laragon\laragon.exe", "--wait-window", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "window_verified"


def test_cli_guard_blocks_input_before_it_is_dispatched(candidate, monkeypatch):
    monkeypatch.setattr(computer_use, "require_window", lambda **kwargs: {"hwnd": 10, "pid": 99})
    clicked = []
    monkeypatch.setattr(computer_use, "click_coords", lambda *args, **kwargs: clicked.append(kwargs))
    assert computer_use.main(["click", "--hwnd", "10", "--expect-pid", "20", "--x", "1", "--y", "1"]) == 1
    assert clicked == []


def test_no_wait_status_does_not_claim_window_ready(launch_environment):
    result = launcher.launch_app(name="Laragon", wait_window=False)
    assert result["status"] == "process_started" and "window" not in result


def test_app_discovery_does_not_import_pythoncom_at_module_level():
    # Regression defense: importing app_discovery must not pull pythoncom into top-level
    # namespace or initialize COM window on current thread's desktop.
    import importlib
    assert "pythoncom" not in discovery.__dict__
    assert "shell" not in discovery.__dict__


def test_spawn_sets_interactive_desktop_when_win32process_available(candidate, monkeypatch):
    captured = {}
    import win32process

    def fake_create_process(app, cmd, pa, ta, inherit, flags, env, cwd, si):
        captured["cmd"] = cmd
        captured["cwd"] = cwd
        captured["lpDesktop"] = getattr(si, "lpDesktop", None)
        return 101, 202, 1234, 5678

    monkeypatch.setattr(win32process, "CreateProcess", fake_create_process)
    monkeypatch.setattr(launcher, "ensure_desktop", lambda: "TargetDesktop")

    proc = launcher._spawn(candidate)
    assert proc.pid == 1234
    assert captured["lpDesktop"] == "TargetDesktop"
    assert captured["cwd"] == candidate.working_directory


def test_is_in_job_returns_bool():
    result = launcher._is_in_job()
    assert isinstance(result, bool)


def test_spawn_in_job_breakaway_failure_triggers_wmi_fallback(candidate, monkeypatch):
    import win32process
    import win32con

    monkeypatch.setattr(launcher, "_is_in_job", lambda: True)
    monkeypatch.setattr(launcher, "ensure_desktop", lambda: "WinSta0\\Default")

    breakaway_tried = []

    def fake_create_process(app, cmd, pa, ta, inherit, flags, env, cwd, si):
        breakaway_tried.append(flags)
        if flags == win32process.CREATE_BREAKAWAY_FROM_JOB:
            raise OSError(5, "Access is denied")
        return 101, 202, 1234, 5678

    monkeypatch.setattr(win32process, "CreateProcess", fake_create_process)

    wmi_called = []
    def fake_spawn_wmi(cmd, cwd, env, desktop):
        wmi_called.append((cmd, cwd, env, desktop))
        return 9999, 8888

    monkeypatch.setattr(launcher, "_spawn_wmi", fake_spawn_wmi)
    monkeypatch.setattr(win32process, "GetExitCodeProcess", lambda h: win32con.STILL_ACTIVE)

    proc = launcher._spawn(candidate)
    assert win32process.CREATE_BREAKAWAY_FROM_JOB in breakaway_tried
    assert len(wmi_called) == 1
    assert wmi_called[0][1] == candidate.working_directory
    assert proc.pid == 9999
    assert proc.poll() is None


def test_screenshot_parser_accepts_json_flag():
    args = computer_use._build_parser().parse_args(["screenshot", "--hwnd", "123", "--out", "shot.png", "--json"])
    assert args.command == "screenshot"
    assert args.hwnd == 123
    assert args.json is True


