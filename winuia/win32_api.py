# -*- coding: utf-8 -*-
"""Small Win32 API facade with pywin32-first and ctypes fallback implementations."""
from __future__ import annotations

import ctypes
import ctypes.wintypes
from typing import Tuple

from .structures import Rect

try:
    import win32api
    import win32con
    import win32gui
except ImportError:
    win32api = None
    win32con = None
    win32gui = None


SM_CXSCREEN = 0
SM_CYSCREEN = 1
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


def get_system_metrics(index: int) -> int:
    """Return a Win32 system metric."""
    if win32api:
        return int(win32api.GetSystemMetrics(index))
    return int(ctypes.windll.user32.GetSystemMetrics(index))


def get_cursor_pos() -> Tuple[int, int]:
    """Return current cursor position."""
    if win32api:
        x, y = win32api.GetCursorPos()
        return int(x), int(y)
    point = ctypes.wintypes.POINT(0, 0)
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def set_cursor_pos(x: int, y: int) -> bool:
    """Set cursor position."""
    if win32api:
        win32api.SetCursorPos((int(x), int(y)))
        return True
    return bool(ctypes.windll.user32.SetCursorPos(x, y))


def get_screen_size() -> Tuple[int, int]:
    """Return primary screen size."""
    return get_system_metrics(SM_CXSCREEN), get_system_metrics(SM_CYSCREEN)


def get_virtual_screen_size() -> Tuple[int, int]:
    """Return virtual desktop size across all monitors."""
    return get_system_metrics(SM_CXVIRTUALSCREEN), get_system_metrics(SM_CYVIRTUALSCREEN)


def get_virtual_screen_rect() -> Rect:
    """Return virtual desktop rectangle across all monitors."""
    left = get_system_metrics(SM_XVIRTUALSCREEN)
    top = get_system_metrics(SM_YVIRTUALSCREEN)
    width = get_system_metrics(SM_CXVIRTUALSCREEN)
    height = get_system_metrics(SM_CYVIRTUALSCREEN)
    return Rect(left, top, left + width, top + height)


def is_point_in_virtual_screen(x: int, y: int) -> bool:
    """Return True if a point is inside the virtual desktop."""
    return get_virtual_screen_rect().contains(x, y)


def get_foreground_window() -> int:
    """Return foreground window handle."""
    if win32gui:
        return int(win32gui.GetForegroundWindow())
    return int(ctypes.windll.user32.GetForegroundWindow())


def set_foreground_window(handle: int) -> bool:
    """Set foreground window."""
    if win32gui:
        try:
            win32gui.SetForegroundWindow(int(handle))
            return True
        except Exception:
            return False
    return bool(ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(handle)))


def bring_window_to_top(handle: int) -> bool:
    """Bring a window to the top of the Z order."""
    if win32gui:
        try:
            win32gui.BringWindowToTop(int(handle))
            return True
        except Exception:
            return False
    return bool(ctypes.windll.user32.BringWindowToTop(ctypes.c_void_p(handle)))
