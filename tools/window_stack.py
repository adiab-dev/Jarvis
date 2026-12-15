"""Briefly let a newly launched app rise above Jarvis, then restore Jarvis."""

from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes


_lock = threading.Lock()
_restore_timer: threading.Timer | None = None
_HWND_TOPMOST = -1
_HWND_NOTOPMOST = -2
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010


def _jarvis_window() -> int | None:
    if not hasattr(ctypes, "windll"):
        return None
    user32 = ctypes.windll.user32
    found = wintypes.HWND()
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL

    def visit(hwnd: int, _lparam: int) -> bool:
        length = user32.GetWindowTextLengthW(hwnd)
        if length:
            title = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, title, len(title))
            if title.value.strip().casefold() == "jarvis":
                found.value = hwnd
                return False
        return True

    callback = callback_type(visit)
    user32.EnumWindows(callback, 0)
    return found.value or None


def _set_jarvis_topmost(topmost: bool) -> None:
    hwnd = _jarvis_window()
    if hwnd is None:
        return
    insert_after = _HWND_TOPMOST if topmost else _HWND_NOTOPMOST
    flags = _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE
    user32 = ctypes.windll.user32
    user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.SetWindowPos(
        wintypes.HWND(hwnd), wintypes.HWND(insert_after),
        0, 0, 0, 0, flags,
    )


def yield_jarvis_for_launch(delay_seconds: float = 1.0) -> None:
    """Temporarily remove Jarvis's topmost status, restoring it after launch."""
    global _restore_timer
    try:
        _set_jarvis_topmost(False)
        with _lock:
            if _restore_timer is not None:
                _restore_timer.cancel()
            _restore_timer = threading.Timer(delay_seconds, _set_jarvis_topmost, args=(True,))
            _restore_timer.daemon = True
            _restore_timer.start()
    except Exception:
        # Window stacking must never prevent an app from launching.
        pass
