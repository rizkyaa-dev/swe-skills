"""Input failure contracts without injecting any real keyboard or mouse input."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clipboard as clipboard_module
import input_actions
import windows_backend


def patch_boundary(monkeypatch, module, environment):
    for name, value in environment.items():
        monkeypatch.setattr(module, name, value)


def test_hotkey_cleanup_attempts_all_releases_after_one_failure(monkeypatch):
    events = []

    def send(inputs):
        events.extend(inputs)
        if inputs[0] == (84, True):
            raise RuntimeError("T release failed")

    env = {"_parse_hotkey": lambda _: [17, 16, 84], "ensure_desktop": lambda: None,
           "_foreground": lambda: 100, "_assert_foreground": lambda _: None,
           "_key_input": lambda vk, up=False: (vk, up), "_send_inputs": send,
           "time": SimpleNamespace(sleep=lambda _: None)}
    patch_boundary(monkeypatch, input_actions, env)
    with pytest.raises(RuntimeError):
        input_actions.send_hotkey("ctrl+shift+t")
    assert (16, True) in events and (17, True) in events


def test_click_guard_rejects_owned_popup_as_parent(monkeypatch):
    env = {"u32": SimpleNamespace(GetAncestor=lambda hwnd, _: hwnd, GetWindow=lambda hwnd, _: {200: 100}.get(hwnd)),
           "GA_ROOT": 2, "GW_OWNER": 4}
    patch_boundary(monkeypatch, windows_backend, env)
    assert not windows_backend._is_within(200, 100, allow_owned=False)


def test_typing_checks_focus_between_characters_and_stops(monkeypatch):
    sent = []
    checks = []

    def guard(hwnd):
        checks.append(hwnd)
        if len(checks) == 4:
            raise RuntimeError("focus changed")

    env = {"_assert_foreground": guard, "_send_inputs": sent.extend,
           "_unicode_char_events": lambda char: [char], "UNICODE_SETTLE_S": 0.05,
           "time": SimpleNamespace(sleep=lambda _: None)}
    patch_boundary(monkeypatch, input_actions, env)
    with pytest.raises(RuntimeError, match="focus changed"):
        input_actions._type_unicode("abcdef", 123)
    assert sent == ["a", "b", "c"]
    assert checks == [123] * 4


def clipboard_environment(monkeypatch, fail_write=False, mutate_on_settle=False):
    clipboard = {"text": "previous", "sequence": 1}

    class ClipboardError(Exception):
        pass

    def empty():
        clipboard.update(text=None, sequence=clipboard["sequence"] + 1)

    def set_text(fmt, text):
        if fail_write and text == "payload":
            raise ClipboardError("payload write failed")
        clipboard.update(text=text, sequence=clipboard["sequence"] + 1)

    api = SimpleNamespace(OpenClipboard=lambda: None, CloseClipboard=lambda: None,
                          EnumClipboardFormats=lambda previous: 13 if previous == 0 and clipboard["text"] is not None else 0,
                          GetClipboardData=lambda _: clipboard["text"], EmptyClipboard=empty,
                          SetClipboardData=set_text, IsClipboardFormatAvailable=lambda _: clipboard["text"] is not None)
    monkeypatch.setitem(sys.modules, "win32clipboard", api)
    monkeypatch.setitem(sys.modules, "pywintypes", SimpleNamespace(error=ClipboardError))

    def sleep(_):
        if mutate_on_settle:
            clipboard.update(text="external", sequence=clipboard["sequence"] + 1)

    environment = {"time": SimpleNamespace(sleep=sleep), "sys": sys,
                   "u32": SimpleNamespace(GetClipboardSequenceNumber=lambda: clipboard["sequence"]),
                   "CF_UNICODETEXT": 13, "PLAIN_TEXT_FORMATS": {1, 7, 13, 16}, "VK_CONTROL": 17,
                   "PASTE_SETTLE_S": 0.8, "_assert_foreground": lambda _: None,
                   "_send_inputs": lambda _: None, "_key_input": lambda *args, **kwargs: None}
    patch_boundary(monkeypatch, clipboard_module, {name: environment[name] for name in ("time", "u32")})
    return clipboard, ClipboardError


def test_failed_payload_write_restores_previous_clipboard(monkeypatch):
    clipboard, error = clipboard_environment(monkeypatch, fail_write=True)
    with pytest.raises(error, match="payload write failed"):
        clipboard_module.paste_text("payload", False, lambda: None)
    assert clipboard["text"] == "previous"


def test_external_clipboard_change_is_preserved(monkeypatch):
    clipboard, _ = clipboard_environment(monkeypatch, mutate_on_settle=True)
    with pytest.raises(RuntimeError, match="hijacked"):
        clipboard_module.paste_text("payload", False, lambda: None)
    assert clipboard["text"] == "external"


def test_successful_paste_restores_previous_clipboard(monkeypatch):
    clipboard, _ = clipboard_environment(monkeypatch)
    clipboard_module.paste_text("payload", False, lambda: None)
    assert clipboard["text"] == "previous"


@pytest.mark.parametrize("use_alt", [False, True])
def test_foreground_request_never_injects_mouse_motion(monkeypatch, use_alt):
    inputs, attachments, requests = [], [], []
    api = SimpleNamespace(
        GetWindowThreadProcessId=lambda *args: 2,
        AttachThreadInput=lambda current, foreground, attach: attachments.append(attach) or True,
        SetForegroundWindow=lambda hwnd: requests.append(hwnd), BringWindowToTop=lambda hwnd: None)
    patch_boundary(monkeypatch, windows_backend, {
        "u32": api, "k32": SimpleNamespace(GetCurrentThreadId=lambda: 1), "_foreground": lambda: 100,
        "_send_inputs": inputs.extend, "_mouse_input": lambda *args: ("mouse", args),
        "_key_input": lambda key, up=False: ("key", key, up)})
    windows_backend._request_foreground(200, use_alt)
    assert attachments == [True, False] and requests == [200]
    assert not any(item[0] == "mouse" for item in inputs)
    assert len(inputs) == (2 if use_alt else 0)


def test_alt_activation_failure_releases_key_and_detaches_threads(monkeypatch):
    inputs, attachments = [], []

    def send(events):
        inputs.extend(events)
        if events == [("key", False)]:
            raise RuntimeError("Alt press partly delivered")

    patch_boundary(monkeypatch, windows_backend, {
        "u32": SimpleNamespace(GetWindowThreadProcessId=lambda *args: 2,
                               AttachThreadInput=lambda a, b, attach: attachments.append(attach) or True),
        "k32": SimpleNamespace(GetCurrentThreadId=lambda: 1), "_foreground": lambda: 100,
        "_send_inputs": send, "_key_input": lambda key, up=False: ("key", up)})
    with pytest.raises(RuntimeError, match="partly delivered"):
        windows_backend._request_foreground(200, True)
    assert inputs == [("key", False), ("key", True)] and attachments == [True, False]
