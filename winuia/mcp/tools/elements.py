from __future__ import annotations
import json
import time
from winuia.mcp.compat import FastMCP
from winuia.mcp.services.common import (
    bounded_json,
    control_info,
    control_text,
    error_json,
    get_uia_window,
    guarded,
    resolve_path,
)
from winuia.mcp.services.locator import tree_snapshot, find_controls as _find_controls


def register(mcp: FastMCP):
    @mcp.tool()
    @guarded
    def get_control_tree(hwnd: int, max_depth: int = 3, max_nodes: int = 150) -> str:
        """Get a bounded UI Automation tree for a window HWND. Child-index paths are temporary."""
        return bounded_json(tree_snapshot(get_uia_window(hwnd), max_depth, max_nodes))

    @mcp.tool()
    @guarded
    def find_controls(hwnd: int, name: str = "", automation_id: str = "",
                      control_type: str = "", max_depth: int = 8, limit: int = 30) -> str:
        """Find controls by substring name, exact AutomationId and/or control type.

        Reports whether the limit or the depth limit stopped the search, so a
        shallow or truncated result is not mistaken for "no such control".
        """
        if not any((name, automation_id, control_type)):
            return error_json(ValueError("Provide at least one of name, automation_id or control_type"))
        return bounded_json(_find_controls(get_uia_window(hwnd), name, automation_id,
                                           control_type, max_depth, limit))

    @mcp.tool()
    @guarded
    def find_controls_by_xpath(hwnd: int, xpath: str, limit: int = 30) -> str:
        """Find controls with the project's UIXPath engine and return UIA properties.

        Results intentionally have no child-index path. Use click_control_by_xpath
        for an action so the control is resolved again at execution time.
        """
        xpath = str(xpath).strip()
        if not xpath:
            return error_json(ValueError("xpath must be non-empty"))
        from winuia import UIXPath
        limit = max(1, min(int(limit), 100))
        engine = UIXPath(get_uia_window(hwnd), cache=False)
        matches = engine.find_all(xpath, refresh=True) or []
        rows = []
        for ctrl in matches[:limit]:
            row = control_info(ctrl)
            row.pop("path", None)
            rows.append(row)
        return bounded_json({
            "xpath": xpath,
            "count": len(matches),
            "returned": len(rows),
            "truncated": len(matches) > limit,
            "controls": rows,
        })

    @mcp.tool()
    @guarded
    def get_control_info(hwnd: int, path: list[int]) -> str:
        """Read properties for a control using its child-index path from a recent tree/find result."""
        return bounded_json(control_info(resolve_path(hwnd, path), path))

    @mcp.tool()
    @guarded
    def get_control_text(hwnd: int, path: list[int], max_chars: int = 2000) -> str:
        """Read a control's text or value (ValuePattern, TextPattern, LegacyIAccessible, Name)."""
        return bounded_json(control_text(resolve_path(hwnd, path), max_chars))

    @mcp.tool()
    @guarded
    def get_focused_control() -> str:
        """Return the currently focused UIA control, if Windows exposes one."""
        from winuia import GetFocusedControl
        ctrl = GetFocusedControl()
        if ctrl is None:
            return json.dumps({"found": False, "control": None}, ensure_ascii=False)
        info = control_info(ctrl)
        info.pop("path", None)
        return bounded_json({
            "found": True,
            "control": info,
            "note": "No child-index path is returned; locate the control from its window tree before acting.",
        })

    @mcp.tool()
    @guarded
    def wait_for_property(hwnd: int, path: list[int], property_id: int,
                          expected_value: str = "", match: str = "equals",
                          timeout: float = 10.0, interval: float = 0.2) -> str:
        """Wait for a UIA property by numeric PropertyId.

        match may be equals, contains, regex or nonempty. Values are compared
        as strings. Passing an empty expected_value with equals waits for an
        empty value; use nonempty to wait until any value is present.
        """
        import re
        from winuia import PropertyId
        try:
            property_id = int(property_id)
            PropertyId(property_id)
        except Exception:
            return error_json(ValueError("property_id must be a valid UIA PropertyId"),
                              property_id=property_id)
        match = str(match).strip().lower()
        if match not in ("equals", "contains", "regex", "nonempty"):
            return error_json(ValueError("match must be equals, contains, regex or nonempty"),
                              match=match)
        timeout = max(0.1, min(float(timeout), 120.0))
        interval = max(0.05, min(float(interval), 5.0))
        expected_text = str(expected_value)
        pattern = None
        if match == "regex":
            try:
                pattern = re.compile(expected_text)
            except re.error as exc:
                return error_json(ValueError(f"Invalid regex: {exc}"), pattern=expected_text)
        deadline = time.monotonic() + timeout
        attempts = 0
        last_value = None
        last_error = ""
        while True:
            attempts += 1
            try:
                ctrl = resolve_path(hwnd, path)
                last_value = ctrl.GetPropertyValue(property_id)
                text = "" if last_value is None else str(last_value)
                if match == "equals" and text == expected_text:
                    matched = True
                elif match == "contains" and expected_text.casefold() in text.casefold():
                    matched = True
                elif match == "regex" and pattern.search(text):
                    matched = True
                elif match == "nonempty" and text != "":
                    matched = True
                else:
                    matched = False
                if matched:
                    return bounded_json({
                        "found": True,
                        "property_id": property_id,
                        "value": last_value,
                        "match": match,
                        "attempts": attempts,
                    })
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
            if time.monotonic() >= deadline:
                return bounded_json({
                    "found": False,
                    "property_id": property_id,
                    "value": last_value,
                    "match": match,
                    "timeout": timeout,
                    "attempts": attempts,
                    "last_error": last_error,
                })
            time.sleep(interval)

    @mcp.tool()
    @guarded
    def wait_for_control(hwnd: int, name: str = "", automation_id: str = "",
                         control_type: str = "", timeout: float = 10.0, interval: float = 0.5,
                         max_depth: int = 8, limit: int = 5) -> str:
        """Wait until a matching control appears (bounded polling, no busy loop).

        Distinguishes three outcomes: found, polled without a match, and the
        lookup itself kept failing (reported as an error, not as a timeout).
        """
        if not any((name, automation_id, control_type)):
            return error_json(ValueError("Provide at least one of name, automation_id or control_type"))
        timeout = max(0.1, min(float(timeout), 120.0))
        interval = max(0.05, min(float(interval), 5.0))
        deadline = time.monotonic() + timeout
        attempts = 0
        successful_polls = 0
        last_error = ""
        while True:
            attempts += 1
            try:
                found = _find_controls(get_uia_window(hwnd), name, automation_id,
                                       control_type, max_depth, limit)
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
            else:
                successful_polls += 1
                if found["count"]:
                    payload = dict(found)
                    payload.update({"found": True, "attempts": attempts})
                    return bounded_json(payload)
            if time.monotonic() >= deadline:
                if not successful_polls:
                    return error_json(
                        RuntimeError(f"Control lookup kept failing for {timeout}s: {last_error}"),
                        attempts=attempts, timeout=timeout)
                return bounded_json({
                    "found": False,
                    "timeout": timeout,
                    "attempts": attempts,
                    "poll_errors": attempts - successful_polls,
                    "last_error": last_error,
                })
            time.sleep(interval)
