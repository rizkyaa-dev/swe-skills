"""Verified plaintext clipboard transaction that preserves concurrent user changes."""

from __future__ import annotations

import sys
import time
from contextlib import contextmanager
from typing import Callable

from windows_backend import CF_UNICODETEXT, PASTE_SETTLE_S, PLAIN_TEXT_FORMATS, u32


class _Clipboard:
    """Own clipboard locks only for snapshot, mutation, and verification."""

    def __init__(self):
        try:
            import pywintypes
            import win32clipboard
        except ImportError as exc:
            raise RuntimeError("Paste mode requires pywin32 (pip install pywin32); use method 'unicode' instead") from exc
        self.api = win32clipboard
        self.error_type = pywintypes.error

    @contextmanager
    def opened(self):
        for attempt in range(20):
            try:
                self.api.OpenClipboard()
                break
            except self.error_type as exc:
                if attempt == 19:
                    raise RuntimeError(f"Clipboard stayed locked by another process: {exc}") from exc
                time.sleep(0.05)
        try:
            yield
        finally:
            try:
                self.api.CloseClipboard()
            except self.error_type as exc:
                # 1418 means the lock is already closed or ownership was stolen.
                if getattr(exc, "winerror", None) != 1418:
                    raise

    def snapshot(self):
        with self.opened():
            formats, fmt = [], 0
            while True:
                fmt = self.api.EnumClipboardFormats(fmt)
                if not fmt:
                    break
                formats.append(fmt)
            text = self.api.GetClipboardData(CF_UNICODETEXT) if CF_UNICODETEXT in formats else None
            return formats, text

    def validate(self, text, sequence, message):
        with self.opened():
            current = (self.api.GetClipboardData(CF_UNICODETEXT)
                       if self.api.IsClipboardFormatAvailable(CF_UNICODETEXT) else None)
            if current != text or u32.GetClipboardSequenceNumber() != sequence:
                raise RuntimeError(message)

    def restore(self, previous, payload, sequence):
        with self.opened():
            current = (self.api.GetClipboardData(CF_UNICODETEXT)
                       if self.api.IsClipboardFormatAvailable(CF_UNICODETEXT) else None)
            if sequence is None:
                return
            if current == payload and u32.GetClipboardSequenceNumber() == sequence:
                self.api.EmptyClipboard()
                if previous is not None:
                    self.api.SetClipboardData(CF_UNICODETEXT, previous)
            else:
                print("WARNING: clipboard changed externally; preserving its newer contents", file=sys.stderr)


def paste_text(text: str, allow_clobber: bool, inject_paste: Callable[[], None]) -> None:
    """Temporarily supply verified text while the caller injects its targeted paste."""
    clipboard = _Clipboard()
    formats, previous = clipboard.snapshot()
    if formats and previous is None and not allow_clobber:
        raise RuntimeError(
            "Clipboard holds non-text data (image/files) that cannot be restored after pasting. "
            "Use method 'unicode', or pass --clobber-clipboard to discard it."
        )
    if set(formats) - PLAIN_TEXT_FORMATS and previous is not None:
        print("WARNING: clipboard rich-text formatting will be restored as plain text", file=sys.stderr)

    sequence = payload = prior_exc = None
    try:
        with clipboard.opened():
            clipboard.api.EmptyClipboard()
            # Track the empty payload as ours even if SetClipboardData fails.
            sequence = u32.GetClipboardSequenceNumber()
            clipboard.api.SetClipboardData(CF_UNICODETEXT, text)
            payload = text
            sequence = u32.GetClipboardSequenceNumber()
            if clipboard.api.GetClipboardData(CF_UNICODETEXT) != text:
                raise RuntimeError("Clipboard verification failed after write; refusing to paste")
        clipboard.validate(text, sequence, "Clipboard verification failed before paste; external mutation detected")
        inject_paste()
        time.sleep(PASTE_SETTLE_S)
        clipboard.validate(text, sequence, "Clipboard verification failed: clipboard was hijacked during paste operation")
    except BaseException as exc:
        prior_exc = exc
        raise
    finally:
        try:
            clipboard.restore(previous, payload, sequence)
        except Exception as restore_exc:
            raise RuntimeError(f"Failed to restore clipboard after paste ({restore_exc})") from (prior_exc or restore_exc)
