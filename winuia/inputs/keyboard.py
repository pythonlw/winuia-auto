# -*- coding: utf-8 -*-
"""pynput keyboard helpers."""
from __future__ import annotations

from typing import Any, Dict

from pynput.keyboard import Controller, Key


keyboard = Controller()

SPECIAL_KEYS: Dict[str, Any] = {
    'backspace': Key.backspace,
    'ctrl': Key.ctrl,
    'control': Key.ctrl,
    'alt': Key.alt,
    'shift': Key.shift,
    'enter': Key.enter,
    'return': Key.enter,
    'tab': Key.tab,
    'esc': Key.esc,
    'escape': Key.esc,
    'space': Key.space,
    'delete': Key.delete,
    'del': Key.delete,
    'up': Key.up,
    'down': Key.down,
    'left': Key.left,
    'right': Key.right,
    'home': Key.home,
    'end': Key.end,
    'pageup': Key.page_up,
    'pagedown': Key.page_down,
    'insert': Key.insert,
    'win': Key.cmd,
    'cmd': Key.cmd,
}
SPECIAL_KEYS.update({
    key.name.lower(): key
    for key in Key
    if key.name is not None
})

_MODIFIER_NAMES = {'ctrl', 'control', 'alt', 'shift', 'win', 'cmd'}

__all__ = ['keyboard', 'SPECIAL_KEYS', 'Press_Hotkey']


def _require_keyboard():
    return keyboard


def _normalize_key(key: Any) -> Any:
    if not isinstance(key, str):
        return key
    keyName = key.lower()
    return SPECIAL_KEYS.get(keyName, key)


def Press_Hotkey(*keys: Any) -> None:
    """
    Press and release one key or a hotkey sequence using pynput.

    Examples:
        Press_Hotkey('ctrl', 'a')
        Press_Hotkey('backspace')
        Press_Hotkey('ctrl', 'v')
        Press_Hotkey('ctrl', 'shift', 'a')
    """
    if not keys:
        return

    keyboardController = _require_keyboard()
    modifiers = [key for key in keys[:-1] if isinstance(key, str) and key.lower() in _MODIFIER_NAMES]
    mainKey = keys[-1]
    allKeys = [_normalize_key(key) for key in modifiers]
    allKeys.append(_normalize_key(mainKey))

    for key in allKeys[:-1]:
        keyboardController.press(key)

    try:
        keyboardController.press(allKeys[-1])
        keyboardController.release(allKeys[-1])
    finally:
        for key in reversed(allKeys[:-1]):
            keyboardController.release(key)
