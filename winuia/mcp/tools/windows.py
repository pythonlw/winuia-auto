from __future__ import annotations
import json
import time
from winuia.mcp.compat import FastMCP
from winuia.mcp.services.common import (
    bounded_json,
    error_json,
    get_window_by_hwnd,
    guarded,
)


def _window_row(window) -> dict:
    rect = window.get_rect()
    return {
        "hwnd": int(window.hwnd),
        "title": window.get_title(),
        "class_name": window.get_class_name(),
        "process_id": window.get_process_id(),
        "visible": bool(window.is_visible()),
        "rect": ([int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)]
                 if rect else None),
    }


def _foreground_hwnd() -> int:
    from winuia import GetForegroundWindow
    return int(GetForegroundWindow())


def _state_flags(window) -> dict:
    flags = {}
    for attr, key in (("is_minimized", "minimized"), ("is_maximized", "maximized")):
        try:
            flags[key] = bool(getattr(window, attr)())
        except Exception:
            pass
    return flags


def _state_verified(window, action: str):
    """Read the window state back after a state change.

    winuia's minimize()/maximize() return the *previous* ShowWindow state, so
    confirming the new state is more reliable than trusting the return value.
    Returns None when the state cannot be read back at all.
    """
    try:
        if action == "minimize":
            return bool(window.is_minimized())
        if action == "maximize":
            return bool(window.is_maximized())
        if action == "restore":
            return bool(window.is_visible() and not window.is_minimized()
                        and not window.is_maximized())
        if action == "show":
            return bool(window.is_visible())
        if action == "hide":
            return not bool(window.is_visible())
    except Exception:
        return None
    return None  # topmost/untopmost cannot be read back with the current API


def register(mcp: FastMCP):
    @mcp.tool()
    @guarded
    def list_windows(visible_only: bool = True, limit: int = 200) -> str:
        """List top-level Windows windows with title, hwnd, class, pid, visibility and rectangle."""
        from winuia import NonUIAWindow
        limit = max(1, min(int(limit), 500))
        rows = []
        errors = []
        for window in NonUIAWindow.find_all(visibleOnly=visible_only):
            try:
                if visible_only and not window.is_visible():
                    continue
                rows.append(_window_row(window))
            except Exception as exc:
                if len(errors) < 5:
                    errors.append(f"{type(exc).__name__}: {exc}")
                continue
        payload = {
            "count": len(rows),
            "returned": min(len(rows), limit),
            "truncated": len(rows) > limit,
            "windows": rows[:limit],
        }
        if errors:
            payload["skipped_unreadable"] = len(errors)
            payload["errors"] = errors
        else:
            payload["skipped_unreadable"] = 0
        return bounded_json(payload)

    @mcp.tool()
    @guarded
    def get_active_window() -> str:
        """Return the current foreground window information."""
        from winuia import NonUIAWindow
        hwnd = _foreground_hwnd()
        if not hwnd:
            return error_json(LookupError("No foreground window"))
        return json.dumps({"found": True, "window": _window_row(NonUIAWindow.from_handle(hwnd))},
                          ensure_ascii=False)

    @mcp.tool()
    @guarded
    def get_window_info(hwnd: int) -> str:
        """Return title, class, process, visibility, rectangle and window state for one HWND."""
        window = get_window_by_hwnd(hwnd)
        payload = {"found": True, "window": _window_row(window)}
        payload["window"].update(_state_flags(window))
        return json.dumps(payload, ensure_ascii=False)

    @mcp.tool()
    @guarded
    def activate_window(hwnd: int) -> str:
        """Activate a top-level window by its HWND from list_windows."""
        window = get_window_by_hwnd(hwnd)
        activated = bool(window.activate())
        foreground = _foreground_hwnd()
        return json.dumps({
            "ok": activated,
            "hwnd": hwnd,
            "title": window.get_title(),
            "foreground_hwnd": foreground,
            "verified": activated and foreground == int(hwnd),
            "note": "Windows focus rules can block activation; check verified before sending input.",
        }, ensure_ascii=False)

    @mcp.tool()
    @guarded
    def wait_for_window(title: str = "", class_name: str = "", regex_title: str = "",
                        timeout: float = 10.0, interval: float = 0.5) -> str:
        """Wait for a top-level window to appear (bounded polling, no busy loop)."""
        from winuia import NonUIAWindow
        if not any((title, class_name, regex_title)):
            return error_json(ValueError("Provide at least one of title, class_name or regex_title"))
        timeout = max(0.1, min(float(timeout), 120.0))
        interval = max(0.05, min(float(interval), 5.0))
        deadline = time.monotonic() + timeout
        attempts = 0
        successful_polls = 0
        last_error = ""
        while True:
            attempts += 1
            try:
                window = NonUIAWindow.find_one(
                    title=title or None,
                    regexTitle=regex_title or None,
                    className=class_name or None,
                )
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                window = None
            else:
                successful_polls += 1
            if window is not None:
                return json.dumps({"found": True, "window": _window_row(window)}, ensure_ascii=False)
            if time.monotonic() >= deadline:
                if not successful_polls:
                    return error_json(
                        RuntimeError(f"Window lookup kept failing for {timeout}s: {last_error}"),
                        attempts=attempts, timeout=timeout)
                return json.dumps({"found": False, "timeout": timeout, "attempts": attempts,
                                   "poll_errors": attempts - successful_polls,
                                   "last_error": last_error}, ensure_ascii=False)
            time.sleep(interval)

    @mcp.tool()
    @guarded
    def set_window_state(hwnd: int, state: str) -> str:
        """Change window state: minimize, maximize, restore, show, hide, topmost or untopmost."""
        window = get_window_by_hwnd(hwnd)
        action = str(state).strip().lower()
        actions = {
            "minimize": lambda: window.minimize(),
            "maximize": lambda: window.maximize(),
            "restore": lambda: window.restore(),
            "show": lambda: window.show(),
            "hide": lambda: window.hide(),
            "topmost": lambda: window.set_topmost(True),
            "untopmost": lambda: window.set_topmost(False),
        }
        if action not in actions:
            return error_json(ValueError(f"state must be one of {sorted(actions)}"), state=state)
        ok = bool(actions[action]())
        still_open = bool(window.exists())
        payload = {"ok": ok, "hwnd": hwnd, "state": action, "window_exists": still_open}
        if still_open:
            payload.update(_state_flags(window))
        observed = _state_verified(window, action) if still_open else None
        if observed is None:
            # The state cannot be read back (topmost) or the window is gone.
            payload["verified"] = ok
            payload["note"] = ("This state cannot be read back through the API, so verified "
                               "mirrors the call result; confirm it in the UI.")
        else:
            payload["verified"] = observed
            payload["note"] = "verified is based on the window state read back after the call."
        if still_open and not ok and observed:
            payload["already_in_state"] = True
            payload["note"] = ("The window was already in that state, which is why the underlying "
                               "call reported no change.")
        return json.dumps(payload, ensure_ascii=False)

    @mcp.tool()
    @guarded
    def move_resize_window(hwnd: int, x: int, y: int, width: int, height: int,
                           repaint: bool = True) -> str:
        """Move and resize a window using screen coordinates and a positive width/height."""
        if int(width) <= 0 or int(height) <= 0:
            return error_json(ValueError("width and height must be positive"),
                              width=width, height=height)
        window = get_window_by_hwnd(hwnd)
        requested = [int(x), int(y), int(width), int(height)]
        called = bool(window.move_resize(*requested, repaint=bool(repaint)))
        rect = window.get_rect()
        actual = ([int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)]
                  if rect else None)
        verified = bool(actual and actual == [requested[0], requested[1],
                                             requested[0] + requested[2],
                                             requested[1] + requested[3]])
        return json.dumps({
            "ok": called,
            "hwnd": int(hwnd),
            "requested_rect": requested,
            "actual_rect": actual,
            "verified": verified,
            "note": "Window managers and DPI constraints can adjust the requested rectangle.",
        }, ensure_ascii=False)

    @mcp.tool()
    @guarded
    def close_window(hwnd: int) -> str:
        """Ask a window to close (WM_CLOSE). The application may show a save-changes dialog."""
        window = get_window_by_hwnd(hwnd)
        title = window.get_title()
        requested = bool(window.close())
        time.sleep(0.4)
        still_open = bool(window.exists())
        return json.dumps({
            "ok": requested,
            "hwnd": hwnd,
            "title": title,
            "window_closed": not still_open,
            "verified": not still_open,
            "note": "A confirmation dialog may still be open; check list_windows before assuming success.",
        }, ensure_ascii=False)
