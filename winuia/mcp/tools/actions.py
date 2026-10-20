from __future__ import annotations
import json
import re
import time
from winuia.mcp.compat import FastMCP
from winuia.mcp.services.common import (
    bounded_json,
    control_info,
    control_current_value,
    error_json,
    get_window_by_hwnd,
    guarded,
    resolve_path,
    serialized_input,
    verify_control_identity,
    get_uia_window,
)


# Shortcuts that destroy work or close things. They are refused unless the
# caller passes confirm_risky=True.
_RISKY_SHORTCUTS = (
    (frozenset({"alt", "f4"}), "alt+f4 (close the active window)"),
    (frozenset({"ctrl", "w"}), "ctrl+w (close a tab or document)"),
    (frozenset({"ctrl", "q"}), "ctrl+q (quit the application)"),
    (frozenset({"shift", "delete"}), "shift+delete (permanent delete)"),
)


def _rect_bounds(window) -> tuple:
    rect = window.get_rect()
    if not rect:
        raise LookupError("Could not read the window rectangle")
    return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)


def _is_enabled(ctrl) -> bool:
    try:
        return bool(ctrl.IsEnabled)
    except Exception:
        return True


def _risky_shortcut(keys: str) -> str:
    """Return a description when the key string contains a destructive shortcut."""
    tokens = set(re.findall(r"[a-z0-9]+", str(keys).lower()))
    for combo, description in _RISKY_SHORTCUTS:
        if combo <= tokens:
            return description
    return ""


def _read_back(ctrl, expected=None, attempts: int = 3, interval: float = 0.1):
    """Read the control value, retrying briefly while it still differs from expected."""
    value = None
    for index in range(max(1, attempts)):
        try:
            value = control_current_value(ctrl)
        except Exception as exc:
            return None, str(exc)
        if value is None or expected is None or value == expected or index == attempts - 1:
            return value, ""
        time.sleep(interval)
    return value, ""


def _identity_error(ctrl, expect_name: str, expect_automation_id: str):
    mismatch = verify_control_identity(ctrl, expect_name, expect_automation_id)
    return error_json(LookupError(mismatch)) if mismatch else None


def register(mcp: FastMCP):
    @mcp.tool()
    @guarded
    @serialized_input
    def click_control(hwnd: int, path: list[int], double: bool = False,
                      expect_name: str = "", expect_automation_id: str = "") -> str:
        """Click a UIA control by a recent child-index path.

        Pass expect_name/expect_automation_id to guard against a stale path
        pointing at a different control; the click is refused on a mismatch.
        """
        ctrl = resolve_path(hwnd, path)
        error = _identity_error(ctrl, expect_name, expect_automation_id)
        if error:
            return error
        if not _is_enabled(ctrl):
            return json.dumps({"ok": False, "error": "Control is disabled"}, ensure_ascii=False)
        if double:
            ctrl.DoubleClick()
        else:
            ctrl.Click()
        return json.dumps({
            "ok": True,
            "operation_sent": "double_click" if double else "click",
            "verified": False,
            "note": "Re-read the UI (get_control_tree/get_control_text) to verify.",
        }, ensure_ascii=False)

    @mcp.tool()
    @guarded
    @serialized_input
    def click_control_by_xpath(hwnd: int, xpath: str, double: bool = False,
                               expect_name: str = "",
                               expect_automation_id: str = "") -> str:
        """Click exactly one UIXPath match, refusing an ambiguous result.

        The XPath is evaluated again immediately before clicking. Use
        expect_name/expect_automation_id as an additional stale-result guard.
        """
        xpath = str(xpath).strip()
        if not xpath:
            return error_json(ValueError("xpath must be non-empty"))
        from winuia import UIXPath
        matches = UIXPath(get_uia_window(hwnd), cache=False).find_all(xpath, refresh=True) or []
        if not matches:
            return error_json(LookupError("XPath matched no controls"), xpath=xpath)
        if len(matches) != 1:
            return error_json(
                LookupError(f"XPath matched {len(matches)} controls; refine it to one target"),
                xpath=xpath, match_count=len(matches),
            )
        ctrl = matches[0]
        error = _identity_error(ctrl, expect_name, expect_automation_id)
        if error:
            return error
        if not _is_enabled(ctrl):
            return json.dumps({"ok": False, "error": "Control is disabled"}, ensure_ascii=False)
        if double:
            ctrl.DoubleClick()
        else:
            ctrl.Click()
        return json.dumps({
            "ok": True,
            "operation_sent": "double_click" if double else "click",
            "method": "UIXPath",
            "verified": False,
            "note": "Re-read the UI to verify the result.",
        }, ensure_ascii=False)

    @mcp.tool()
    @guarded
    @serialized_input
    def right_click_control(hwnd: int, path: list[int],
                            expect_name: str = "", expect_automation_id: str = "") -> str:
        """Right-click a UIA control; a context menu usually opens afterwards."""
        ctrl = resolve_path(hwnd, path)
        error = _identity_error(ctrl, expect_name, expect_automation_id)
        if error:
            return error
        if not _is_enabled(ctrl):
            return json.dumps({"ok": False, "error": "Control is disabled"}, ensure_ascii=False)
        ctrl.RightClick()
        return json.dumps({
            "ok": True,
            "operation_sent": "right_click",
            "verified": False,
            "note": "A context menu may now be open; inspect the tree before clicking again.",
        }, ensure_ascii=False)

    @mcp.tool()
    @guarded
    @serialized_input
    def set_text(hwnd: int, path: list[int], text: str,
                 expect_name: str = "", expect_automation_id: str = "") -> str:
        """Set text in a UIA control and read the value back to verify it.

        Tries ValuePattern, then LegacyIAccessiblePattern, and only falls back to
        focus + keyboard when neither pattern can set the text.
        """
        ctrl = resolve_path(hwnd, path)
        error = _identity_error(ctrl, expect_name, expect_automation_id)
        if error:
            return error
        if not _is_enabled(ctrl):
            return json.dumps({"ok": False, "error": "Control is disabled"}, ensure_ascii=False)

        pattern = None
        try:
            pattern = ctrl.GetValuePattern()
        except Exception:
            pattern = None

        notes = []
        method = ""
        if pattern is not None:
            try:
                # The boolean return is not trusted on its own: the value read
                # back below decides whether the write actually happened.
                pattern.SetValue(text)
                method = "ValuePattern.SetValue"
            except Exception as exc:
                notes.append(f"ValuePattern.SetValue failed: {exc}")
        else:
            notes.append("The control has no ValuePattern.")

        if not method:
            try:
                legacy = ctrl.GetLegacyIAccessiblePattern()
            except Exception:
                legacy = None
            if legacy is not None:
                try:
                    legacy.SetValue(text)
                    method = "LegacyIAccessiblePattern.SetValue"
                except Exception as exc:
                    notes.append(f"LegacyIAccessiblePattern.SetValue failed: {exc}")

        value, read_error = _read_back(ctrl, text)
        if value is not None and value != text and method and method != "focus_and_send_keys":
            # The pattern reported no error but the value did not change: type it.
            notes.append(f"{method} did not change the value; used the keyboard instead.")
            method = ""

        if not method:
            ctrl.SetFocus()
            from winuia import Press_Hotkey, SendKeys
            Press_Hotkey("ctrl", "a")
            SendKeys(text)
            method = "focus_and_send_keys"
            value, read_error = _read_back(ctrl, text)

        verified = None if value is None else value == text
        payload = {
            "ok": True,
            "method": method,
            "requested": text,
            "value": value,
            "verified": verified,
            "note": ("verified is null when the control value cannot be read; "
                     "otherwise it compares the read-back value with the requested text."),
        }
        if notes:
            payload["notes"] = notes[:5]
        if read_error:
            payload["read_error"] = read_error
        return json.dumps(payload, ensure_ascii=False)

    @mcp.tool()
    @guarded
    @serialized_input
    def send_keys(hwnd: int, keys_or_text: str, confirm_risky: bool = False) -> str:
        """Send winuia SendKeys syntax to a window that must reach the foreground first.

        Destructive shortcuts (alt+f4, ctrl+w, ctrl+q, shift+delete) need
        confirm_risky=True. Even then, global keyboard input races with the user
        taking focus, so `verified` is always false and the UI must be re-read.
        """
        from winuia import GetForegroundWindow, SendKeys
        window = get_window_by_hwnd(hwnd)
        process_id = window.get_process_id()
        activated = bool(window.activate())
        foreground = int(GetForegroundWindow())
        still_same_window = window.exists() and window.get_process_id() == process_id
        if not activated or foreground != int(hwnd) or not still_same_window:
            return json.dumps({
                "ok": False,
                "activated": activated,
                "foreground_hwnd": foreground,
                "target_still_present": still_same_window,
                "error": ("The target window is not confirmed in the foreground, so no keys "
                          "were sent. Call activate_window first, or use set_text for input fields."),
            }, ensure_ascii=False)
        risky = _risky_shortcut(keys_or_text)
        if risky and not confirm_risky:
            return json.dumps({
                "ok": False,
                "error": f"Refusing to send {risky} without confirm_risky=True.",
                "risky_shortcut": risky,
            }, ensure_ascii=False)
        SendKeys(keys_or_text)
        return json.dumps({
            "ok": True,
            "operation_sent": "send_keys",
            "verified": False,
            "note": ("Input went to the foreground window. Keyboard input is global, so a "
                     "focus change between the check and the send cannot be ruled out - "
                     "re-read the UI to confirm the effect."),
        }, ensure_ascii=False)

    @mcp.tool()
    @guarded
    @serialized_input
    def scroll_control(hwnd: int, path: list[int], direction: str = "down", amount: int = 3) -> str:
        """Scroll a control (ScrollPattern when available, otherwise the mouse wheel over it)."""
        ctrl = resolve_path(hwnd, path)
        direction = str(direction).strip().lower()
        if direction not in ("up", "down"):
            return error_json(ValueError("direction must be 'up' or 'down'"), direction=direction)
        amount = max(1, min(int(amount), 20))
        pattern = None
        before = None
        method = ""
        try:
            pattern = ctrl.GetScrollPattern()
        except Exception:
            pattern = None
        if pattern is not None:
            try:
                if pattern.VerticallyScrollable:
                    before = float(pattern.VerticalScrollPercent)
                    step = amount * 10.0
                    target = before + (step if direction == "down" else -step)
                    target = max(0.0, min(100.0, target))
                    if pattern.SetScrollPercent(-1, target):
                        method = "ScrollPattern.SetScrollPercent"
            except Exception:
                method = ""
        if not method:
            if direction == "down":
                ctrl.WheelDown(wheelTimes=amount)
            else:
                ctrl.WheelUp(wheelTimes=amount)
            method = "mouse_wheel"
        after = None
        if pattern is not None and before is not None:
            try:
                after = float(pattern.VerticalScrollPercent)
            except Exception:
                after = None
        return json.dumps({
            "ok": True,
            "method": method,
            "direction": direction,
            "amount": amount,
            "scroll_percent_before": before,
            "scroll_percent_after": after,
            "verified": bool(before is not None and after is not None and after != before),
            "note": "Wheel input is positional; inspect the UI to verify the result.",
        }, ensure_ascii=False)

    @mcp.tool()
    @guarded
    def get_selected_items(hwnd: int, path: list[int], limit: int = 20) -> str:
        """List the selected items of a container control (SelectionPattern)."""
        ctrl = resolve_path(hwnd, path)
        try:
            pattern = ctrl.GetSelectionPattern()
        except Exception as exc:
            return error_json(LookupError(f"This control has no SelectionPattern: {exc}"))
        if not pattern:
            return error_json(LookupError("This control has no SelectionPattern"))
        items = pattern.GetSelection() or []
        limit = max(1, min(int(limit), 100))
        return bounded_json({
            "count": len(items),
            "returned": min(len(items), limit),
            "truncated": len(items) > limit,
            "selected": [control_info(item) for item in items[:limit]],
        })

    @mcp.tool()
    @guarded
    @serialized_input
    def click_coordinates(hwnd: int, x: int, y: int) -> str:
        """Click window-relative coordinates using the visual fallback. Confirm with a screenshot first."""
        window = get_window_by_hwnd(hwnd)
        left, top, right, bottom = _rect_bounds(window)
        if x < 0 or y < 0 or x >= right - left or y >= bottom - top:
            return json.dumps({"ok": False, "error": "Coordinates are outside the window rectangle"},
                              ensure_ascii=False)
        window.click_screen(left + int(x), top + int(y))
        return json.dumps({
            "ok": True,
            "operation_sent": True,
            "verified": False,
            "note": "Coordinates are window-relative; inspect the UI to verify.",
        }, ensure_ascii=False)

    @mcp.tool()
    @guarded
    @serialized_input
    def drag_coordinates(hwnd: int, from_x: int, from_y: int, to_x: int, to_y: int) -> str:
        """Drag between two window-relative points with the left mouse button."""
        from winuia import DragDrop
        window = get_window_by_hwnd(hwnd)
        left, top, right, bottom = _rect_bounds(window)
        width, height = right - left, bottom - top
        for label, x, y in (("from", from_x, from_y), ("to", to_x, to_y)):
            if x < 0 or y < 0 or x >= width or y >= height:
                return error_json(ValueError(f"{label} coordinates are outside the window rectangle"),
                                  point=[x, y])
        DragDrop(left + int(from_x), top + int(from_y), left + int(to_x), top + int(to_y))
        return json.dumps({
            "ok": True,
            "operation_sent": "drag",
            "verified": False,
            "note": "Verify with a screenshot or by re-reading the control tree.",
        }, ensure_ascii=False)
