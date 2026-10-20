"""Shared helpers for MCP tools. Control paths are child-index paths and can expire."""
from __future__ import annotations
import functools
import json
import threading
import time
from typing import Any, Callable, Dict, List, Optional


# Pretty-printed JSON budget for one tool result, and the per-string cap applied
# before the payload is trimmed structurally.
DEFAULT_MAX_CHARS = 18000
# A tiny budget cannot hold even a summary, so the effective minimum is clamped.
MIN_MAX_CHARS = 500
_STRING_CAP = 2000
_STRING_CAP_HARD = 200

# Control types that commonly expose a ValuePattern. Reading the value for every
# node would add a COM round trip per node, so tree snapshots stay cheap.
_VALUE_CONTROL_TYPES = frozenset({
    "EditControl", "ComboBoxControl", "SpinnerControl", "DocumentControl",
    "CustomControl", "DataItemControl", "TreeItemControl",
})

_CORE_ATTRIBUTES = (
    ("Name", "name"),
    ("ClassName", "class_name"),
    ("AutomationId", "automation_id"),
    ("ControlTypeName", "control_type"),
    ("LocalizedControlType", "localized_control_type"),
    ("ProcessId", "process_id"),
    ("NativeWindowHandle", "hwnd"),
    ("IsEnabled", "enabled"),
    ("IsOffscreen", "offscreen"),
)
_CORE_KEYS = ("name", "class_name", "automation_id", "control_type")


_thread_state = threading.local()
_last_error_lock = threading.Lock()
_last_error: Optional[Dict[str, Any]] = None
# UI Automation can be used from each MCP worker thread after COM setup, but
# foreground keyboard and mouse input is process-wide. Serialize the tools
# that change focus or inject input so two MCP calls cannot interleave.
interaction_lock = threading.RLock()


def serialized_input(func: Callable) -> Callable:
    """Run a focus/keyboard/mouse action under the shared interaction lock."""
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any):
        with interaction_lock:
            return func(*args, **kwargs)
    return wrapper


def ensure_uia_thread() -> None:
    """Make UIA/COM usable in the calling thread.

    COM must be initialized per thread, and winuia controls can only be used in
    the thread that created them. The MCP SDK 2.x runs synchronous tool handlers
    on a worker thread, where property reads and ``GetChildren`` would otherwise
    fail silently, so every tool entry point calls this first.
    """
    if getattr(_thread_state, "uia_ready", False):
        return
    from winuia import InitializeUIAutomationInCurrentThread
    try:
        InitializeUIAutomationInCurrentThread()
    except OSError:
        # Already initialized on this thread with another apartment model.
        pass
    _thread_state.uia_ready = True


def error_json(exc: BaseException, **extra: Any) -> str:
    """Serialize an exception into the JSON error envelope used by every tool."""
    payload: Dict[str, Any] = {
        "ok": False,
        "error": str(exc) or exc.__class__.__name__,
        "error_type": exc.__class__.__name__,
    }
    payload.update(extra)
    return json.dumps(payload, ensure_ascii=False)


def record_error(tool: str, exc: BaseException) -> None:
    """Remember the latest guarded tool failure for runtime diagnostics."""
    global _last_error
    with _last_error_lock:
        _last_error = {
            "tool": tool,
            "error": str(exc) or exc.__class__.__name__,
            "error_type": exc.__class__.__name__,
            "timestamp": time.time(),
        }


def get_last_error() -> Optional[Dict[str, Any]]:
    """Return a copy of the latest guarded tool failure, if any."""
    with _last_error_lock:
        return dict(_last_error) if _last_error is not None else None


def guarded(func: Callable) -> Callable:
    """Return a tool function that reports failures instead of leaking them.

    The MCP SDK turns an uncaught exception into a bare "Error executing tool X"
    message and drops the detail, so tool failures are returned as JSON instead.
    """
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any):
        try:
            return func(*args, **kwargs)
        except Exception as exc:  # the point is to report every failure
            record_error(func.__name__, exc)
            return error_json(exc)
    return wrapper


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (list, tuple)):
        return [_plain(x) for x in value]
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    try:
        return str(value)
    except Exception:
        return repr(value)


def _json_len(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, indent=2))


def _cap_strings(value: Any, limit: int) -> Any:
    if isinstance(value, str):
        return value if len(value) <= limit else value[:limit] + "...[truncated]"
    if isinstance(value, list):
        return [_cap_strings(item, limit) for item in value]
    if isinstance(value, dict):
        return {str(key): _cap_strings(item, limit) for key, item in value.items()}
    return value


def _collect_lists(value: Any, found: List[tuple]) -> List[tuple]:
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, list):
                found.append((item, value, key))
            _collect_lists(item, found)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            if isinstance(item, list):
                found.append((item, value, index))
            _collect_lists(item, found)
    return found


def _trim_to_budget(payload: Any, max_chars: int) -> Any:
    """Shrink a JSON-safe payload until it fits, keeping the document valid."""
    work = _cap_strings(payload, _STRING_CAP)
    while _json_len(work) > max_chars:
        slots = [slot for slot in _collect_lists(work, []) if slot[0]]
        if not slots:
            break
        items, parent, _key = max(slots, key=lambda slot: _json_len(slot[0]))
        items.pop()
        if isinstance(parent, dict):
            parent["truncated"] = True
    if _json_len(work) > max_chars:
        work = _cap_strings(work, _STRING_CAP_HARD)
    if _json_len(work) > max_chars:
        summary: Dict[str, Any] = {
            "budget_truncated": True,
            "budget_chars": max_chars,
            "note": "Result exceeded the size budget; narrow the query or lower max_depth/max_nodes.",
        }
        if isinstance(payload, dict):
            summary["keys"] = sorted(str(key) for key in payload.keys())[:50]
        work = summary
    if _json_len(work) > max_chars:
        work = {"budget_truncated": True, "budget_chars": max_chars}
    if isinstance(work, dict):
        # "truncated" is set by a tool that limited its own list; this flag marks
        # a payload that had to be trimmed to fit the serialization budget.
        work.setdefault("budget_truncated", True)
    return work


def bounded_json(data: Any, max_chars: int = DEFAULT_MAX_CHARS) -> str:
    """Serialize data as JSON, trimming it structurally so the result stays parseable."""
    budget = max(MIN_MAX_CHARS, int(max_chars))
    payload = _plain(data)
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if len(text) <= budget:
        return text
    return json.dumps(_trim_to_budget(payload, budget), ensure_ascii=False, indent=2)


def control_value(ctrl: Any) -> Optional[str]:
    """Current value through ValuePattern, or None when the control has no ValuePattern.

    A failing read is raised instead of swallowed so callers can tell
    "this control has no ValuePattern" from "reading the value failed".
    """
    try:
        pattern = ctrl.GetValuePattern()
    except Exception:
        return None
    if not pattern:
        return None
    value = pattern.Value
    return None if value is None else str(value)


def _text_pattern_text(ctrl: Any) -> Optional[str]:
    """Document text through TextPattern, or None when there is no TextPattern."""
    try:
        pattern = ctrl.GetTextPattern()
    except Exception:
        return None
    if not pattern:
        return None
    text = pattern.DocumentRange.GetText(-1)
    return None if text is None else str(text)


def _legacy_value(ctrl: Any) -> Optional[str]:
    """MSAA value through LegacyIAccessiblePattern, or None when it is not available."""
    try:
        pattern = ctrl.GetLegacyIAccessiblePattern()
    except Exception:
        return None
    if not pattern:
        return None
    value = pattern.Value
    return None if value is None else str(value)


def control_current_value(ctrl: Any) -> Optional[str]:
    """Current value through ValuePattern, falling back to LegacyIAccessiblePattern.

    Used for read-back verification after set_text, including controls that only
    expose the MSAA value.
    """
    value = control_value(ctrl)
    if value is not None:
        return value
    return _legacy_value(ctrl)


def control_text(ctrl: Any, max_chars: int = 2000) -> Dict[str, Any]:
    """Readable text of a control: ValuePattern, TextPattern, LegacyIAccessible or Name."""
    limit = max(1, min(int(max_chars), 20000))
    errors: List[str] = []
    for reader, source in ((control_value, "ValuePattern"),
                           (_text_pattern_text, "TextPattern"),
                           (_legacy_value, "LegacyIAccessiblePattern")):
        try:
            text = reader(ctrl)
        except Exception as exc:
            errors.append(f"{source}: {exc}")
            continue
        if text is not None:
            # An empty string is a valid value (for example a cleared input box).
            text = str(text)
            return {"text": text[:limit], "source": source, "truncated": len(text) > limit}
    try:
        name = ctrl.Name
    except Exception as exc:
        errors.append(f"Name: {exc}")
        name = ""
    name = "" if name is None else str(name)
    payload: Dict[str, Any] = {"text": name[:limit], "source": "Name",
                               "truncated": len(name) > limit}
    if errors:
        payload["errors"] = errors[:5]
    return payload


def control_info(ctrl: Any, path: List[int] | None = None) -> Dict[str, Any]:
    """Serialize only stable, useful control properties; never return COM objects."""
    result: Dict[str, Any] = {"path": list(path or [])}
    failures: List[str] = []
    for attr, key in _CORE_ATTRIBUTES:
        try:
            result[key] = _plain(getattr(ctrl, attr))
        except Exception as exc:
            failures.append(f"{attr}: {exc}")
    try:
        rect = ctrl.BoundingRectangle
        result["rect"] = [int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)]
    except Exception as exc:
        failures.append(f"BoundingRectangle: {exc}")
    if result.get("control_type") in _VALUE_CONTROL_TYPES:
        try:
            value = control_value(ctrl)
        except Exception as exc:
            value = None
            failures.append(f"ValuePattern.Value: {exc}")
        if value is not None:
            result["value"] = value
    core_failures = [item for item in failures
                     if item.split(":", 1)[0] in ("Name", "ClassName",
                                                  "AutomationId", "ControlTypeName")]
    if not any(key in result for key in _CORE_KEYS):
        # Every core read failed: surface it instead of returning a silent stub.
        result["unreadable"] = True
        result["errors"] = failures[:5]
    elif core_failures:
        # Partial failures are still worth surfacing: the node looks usable but is not complete.
        result["property_errors"] = core_failures[:5]
    return result


def verify_control_identity(ctrl: Any, expect_name: str = "",
                            expect_automation_id: str = "") -> Optional[str]:
    """Check a resolved control against expected properties before acting on it.

    Child-index paths are not permanent identifiers, so callers can pass the
    name/automation id they saw when the path was captured. Returns an error
    message when the control does not match, otherwise None.
    """
    if expect_name:
        try:
            actual = str(getattr(ctrl, "Name", "") or "")
        except Exception as exc:
            return f"Could not read the control name to check expect_name: {exc}"
        if actual != expect_name:
            return (f"Control name is {actual!r} but expect_name is {expect_name!r}; "
                    "the path is probably stale - inspect the tree again.")
    if expect_automation_id:
        try:
            actual_id = str(getattr(ctrl, "AutomationId", "") or "")
        except Exception as exc:
            return f"Could not read AutomationId to check expect_automation_id: {exc}"
        if actual_id != expect_automation_id:
            return (f"AutomationId is {actual_id!r} but expect_automation_id is "
                    f"{expect_automation_id!r}; the path is probably stale.")
    return None


def get_window_by_hwnd(hwnd: int):
    ensure_uia_thread()
    from winuia import NonUIAWindow
    window = NonUIAWindow.from_handle(int(hwnd))
    if not window.exists():
        raise LookupError(f"Window handle {hwnd} does not exist")
    return window


def get_uia_window(hwnd: int):
    return get_window_by_hwnd(hwnd).to_uia_control()


def resolve_path(hwnd: int, path: List[int]):
    ctrl = get_uia_window(hwnd)
    for index in path:
        children = ctrl.GetChildren()
        if index < 0 or index >= len(children):
            raise LookupError("Control path is stale; inspect the control tree again")
        ctrl = children[index]
    return ctrl
