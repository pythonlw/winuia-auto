"""Regression tests for the MCP tool layer.

The suite stubs the winuia layer, so it never touches the real desktop, moves
the mouse or types keys. Tests that need the MCP SDK are skipped when it is not
installed, because only the tool modules import it.
"""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from winuia.mcp import install_codex
from winuia.mcp.services import common, locator


def _mcp_available():
    try:
        import mcp  # noqa: F401
        import winuia.mcp.compat  # noqa: F401
    except Exception:
        return False
    return True


MCP_AVAILABLE = _mcp_available()
REPO_ROOT = Path(__file__).resolve().parents[1]


class FakeMCP:
    """Minimal stand-in for FastMCP/MCPServer that captures tool functions."""

    def __init__(self):
        self.tools = {}

    def tool(self, *args, **kwargs):
        def decorator(func):
            self.tools[func.__name__] = func
            return func
        return decorator


def load_tools():
    from winuia.mcp.tools import actions, browser, diagnostics, elements, visual, windows
    fake = FakeMCP()
    for module in (windows, elements, actions, browser, visual, diagnostics):
        module.register(fake)
    return fake.tools


class FakeRect:
    def __init__(self, left=100, top=200, right=400, bottom=500):
        self.left, self.top, self.right, self.bottom = left, top, right, bottom


class FakeWindow:
    hwnd = 7

    def __init__(self, minimized=False, maximized=False, visible=True, exists=True):
        self.clicks = []
        self.calls = []
        self._rect = FakeRect()
        self._exists = exists
        self._visible = visible
        self._minimized = minimized
        self._maximized = maximized
        self._topmost = False

    def get_rect(self):
        return self._rect

    def click_screen(self, x, y, **kwargs):
        self.clicks.append((x, y))

    def get_title(self):
        return "Fake window"

    def get_class_name(self):
        return "FakeClass"

    def get_process_id(self):
        return 4242

    def exists(self):
        return self._exists

    def is_visible(self):
        return self._visible

    def is_minimized(self):
        return self._minimized

    def is_maximized(self):
        return self._maximized

    def activate(self):
        self.calls.append("activate")
        return True

    def close(self):
        self.calls.append("close")
        return True

    def show(self):
        self.calls.append("show")
        self._visible = True
        return True

    def hide(self):
        self.calls.append("hide")
        self._visible = False
        return True

    def restore(self):
        self.calls.append("restore")
        self._minimized = self._maximized = False
        return True

    def minimize(self):
        self.calls.append("minimize")
        previous = self._minimized
        self._minimized = True
        return not previous  # winuia returns the previous ShowWindow state

    def maximize(self):
        self.calls.append("maximize")
        previous = self._maximized
        self._maximized = True
        return not previous

    def set_topmost(self, flag):
        self.calls.append(("topmost", flag))
        self._topmost = bool(flag)
        return True

    def move_resize(self, x, y, width, height, repaint=True):
        self.calls.append(("move_resize", x, y, width, height, repaint))
        self._rect = FakeRect(x, y, x + width, y + height)
        return True


class FakeValuePattern:
    def __init__(self, value="", on_set=None):
        self._value = value
        self.on_set = on_set
        self.set_calls = []

    def SetValue(self, text):
        self.set_calls.append(text)
        if self.on_set is not None:
            return self.on_set(self, text)
        self._value = text
        return True

    @property
    def Value(self):
        return self._value


class FakeLegacyPattern:
    def __init__(self, value=""):
        self._value = value

    def SetValue(self, text):
        self._value = text
        return True

    @property
    def Value(self):
        return self._value


class FakeControl:
    """Control stub: IsEnabled/Name/AutomationId plus configurable patterns."""

    def __init__(self, name="", automation_id="", enabled=True, value_pattern=None,
                 legacy_pattern=None, selection=None):
        self.Name = name
        self.AutomationId = automation_id
        self.IsEnabled = enabled
        self._value_pattern = value_pattern
        self._legacy_pattern = legacy_pattern
        self._selection = selection or []
        self.focus_calls = 0

    def GetValuePattern(self):
        return self._value_pattern

    def GetLegacyIAccessiblePattern(self):
        return self._legacy_pattern

    def GetSelectionPattern(self):
        if self._selection is None:
            raise AttributeError("no selection pattern")
        return mock.Mock(GetSelection=mock.Mock(return_value=self._selection))

    def SetFocus(self):
        self.focus_calls += 1

    def Click(self):
        self.clicked = True

    def DoubleClick(self):
        self.clicked = "double"

    def RightClick(self):
        self.clicked = "right"


class BrokenControl:
    """Every property read fails, like a control whose COM proxy died."""

    def __getattr__(self, name):
        raise RuntimeError("COM object is gone")


class ServiceTests(unittest.TestCase):
    """JSON/trimming/text helpers; these do not need the MCP SDK."""

    def test_small_payload_is_untouched(self):
        text = common.bounded_json({"count": 1, "controls": [{"name": "ok"}]})
        payload = json.loads(text)
        self.assertEqual(payload["count"], 1)
        self.assertNotIn("budget_truncated", payload)

    def test_large_payload_stays_valid_json(self):
        payload = {"root": {"children": [{"index": i, "text": "x" * 40} for i in range(300)]}}
        text = common.bounded_json(payload, 1200)
        parsed = json.loads(text)  # must not raise
        self.assertTrue(parsed["budget_truncated"])
        self.assertLessEqual(len(text), 1200 + 200)

    def test_tiny_budget_is_clamped(self):
        text = common.bounded_json({"a": "y" * 5000}, 1)
        parsed = json.loads(text)
        self.assertTrue(parsed["budget_truncated"])
        self.assertLessEqual(len(text), common.MIN_MAX_CHARS)

    def test_nested_list_trimming_marks_the_result(self):
        payload = {"groups": [[{"i": i} for i in range(200)]]}
        parsed = json.loads(common.bounded_json(payload, 800))
        self.assertTrue(parsed["budget_truncated"])

    def test_error_envelope_keeps_type_and_detail(self):
        payload = json.loads(common.error_json(LookupError("Control path is stale")))
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error_type"], "LookupError")
        self.assertIn("stale", payload["error"])

    def test_guarded_returns_error_envelope(self):
        @common.guarded
        def boom():
            raise ValueError("nope")

        payload = json.loads(boom())
        self.assertEqual(payload["error_type"], "ValueError")

    def test_empty_value_is_a_real_result(self):
        ctrl = FakeControl(value_pattern=FakeValuePattern(""))
        result = common.control_text(ctrl)
        self.assertEqual(result["text"], "")
        self.assertEqual(result["source"], "ValuePattern")
        self.assertFalse(result["truncated"])

    def test_unicode_value_round_trips(self):
        ctrl = FakeControl(value_pattern=FakeValuePattern("影刀控制台 / ünïcode"))
        self.assertEqual(common.control_text(ctrl)["text"], "影刀控制台 / ünïcode")

    def test_value_read_failure_is_reported(self):
        class FailingValue:
            @property
            def Value(self):
                raise RuntimeError("read failed")
        ctrl = FakeControl(name="Fallback name", value_pattern=FailingValue())
        result = common.control_text(ctrl)
        self.assertEqual(result["source"], "Name")
        self.assertIn("errors", result)

    def test_control_without_patterns_falls_back_to_name(self):
        result = common.control_text(FakeControl(name="Search box"))
        self.assertEqual(result, {"text": "Search box", "source": "Name", "truncated": False})

    def test_unreadable_control_is_flagged(self):
        result = common.control_info(BrokenControl(), [0])
        self.assertTrue(result["unreadable"])
        self.assertTrue(result["errors"])

    def test_partial_property_failure_is_flagged(self):
        class PartlyBroken:
            Name = "Edit"
            ClassName = "Edit"
            ControlTypeName = "EditControl"
            LocalizedControlType = "edit"
            ProcessId = 1
            NativeWindowHandle = 0
            IsEnabled = True
            IsOffscreen = False
            BoundingRectangle = FakeRect(0, 0, 1, 1)

            @property
            def AutomationId(self):
                raise RuntimeError("no automation id")

        result = common.control_info(PartlyBroken())
        self.assertNotIn("unreadable", result)
        self.assertIn("property_errors", result)

    def test_verify_control_identity_detects_staleness(self):
        ctrl = FakeControl(name="Save", automation_id="btnSave")
        self.assertIsNone(common.verify_control_identity(ctrl, "Save", "btnSave"))
        self.assertIn("stale", common.verify_control_identity(ctrl, "Delete"))
        self.assertIn("stale", common.verify_control_identity(ctrl, "", "btnDelete"))

    def test_find_controls_reports_limits(self):
        class Node:
            def __init__(self, name, children=()):
                self.Name = name
                self.ClassName = "Node"
                self.AutomationId = ""
                self.ControlTypeName = "TextControl"
                self.LocalizedControlType = "text"
                self.ProcessId = 1
                self.NativeWindowHandle = 0
                self.IsEnabled = True
                self.IsOffscreen = False
                self.BoundingRectangle = FakeRect(0, 0, 1, 1)
                self._children = list(children)

            def GetChildren(self):
                return list(self._children)

            def GetFirstChildControl(self):
                return self._children[0] if self._children else None

        leaf = Node("match")
        deep = Node("level1", [Node("level2", [leaf])])
        limited = locator.find_controls(deep, name="match", max_depth=8, limit=1)
        self.assertEqual(limited["count"], 1)
        self.assertTrue(limited["limit_reached"], "a full limit means there may be more matches")
        shallow = locator.find_controls(deep, name="match", max_depth=1)
        self.assertEqual(shallow["count"], 0)
        self.assertTrue(shallow["depth_limit_reached"])
        bounded = locator.find_controls(deep, name="", control_type="text", limit=1)
        self.assertTrue(bounded["limit_reached"])


@unittest.skipUnless(MCP_AVAILABLE, "MCP SDK is not installed")
class ToolResultTests(unittest.TestCase):
    """Every tool returns parseable JSON, including on failure."""

    def setUp(self):
        self.tools = load_tools()

    def test_expected_tools_are_registered(self):
        expected = {
            "list_windows", "get_active_window", "get_window_info", "activate_window",
            "wait_for_window", "set_window_state", "move_resize_window", "close_window",
            "get_control_tree", "find_controls", "get_control_info", "get_control_text",
            "find_controls_by_xpath", "get_focused_control", "wait_for_property",
            "wait_for_control", "click_control", "click_control_by_xpath",
            "right_click_control", "set_text", "send_keys", "scroll_control",
            "get_selected_items", "click_coordinates", "drag_coordinates", "browser_windows",
            "browser_tabs", "browser_state", "browser_navigate", "browser_back",
            "browser_forward", "browser_reload", "browser_select_tab", "browser_new_tab",
            "browser_close_tab", "browser_page_text", "browser_links",
            "browser_execute_javascript", "take_screenshot", "capture_screen",
            "capture_region", "ocr_find_text", "click_ocr_text", "find_image",
            "wait_image", "click_image", "get_runtime_status", "get_last_error",
        }
        self.assertEqual(set(self.tools), expected)

    def test_missing_window_is_an_error_envelope(self):
        result = json.loads(self.tools["get_control_tree"](999999))
        self.assertFalse(result["ok"])
        self.assertIn(result["error_type"], ("ValueError", "LookupError"))

    def test_stale_control_path_is_reported(self):
        from winuia.mcp.tools import elements
        with mock.patch.object(elements, "get_uia_window",
                               side_effect=LookupError("stale path")):
            result = json.loads(self.tools["get_control_tree"](7))
        self.assertFalse(result["ok"])
        self.assertIn("stale path", result["error"])

    def test_list_windows_reports_counts_and_errors(self):
        fake = FakeWindow()
        with mock.patch("winuia.NonUIAWindow.find_all", return_value=[fake]):
            result = json.loads(self.tools["list_windows"]())
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["skipped_unreadable"], 0)

    def test_find_controls_by_xpath_returns_properties_without_fake_paths(self):
        from winuia.mcp.tools import elements
        engine = mock.Mock()
        engine.find_all.return_value = [FakeControl("Save", "btnSave")]
        with mock.patch.object(elements, "get_uia_window", return_value="root"), \
                mock.patch("winuia.UIXPath", return_value=engine):
            result = json.loads(self.tools["find_controls_by_xpath"](
                7, "//Button[@AutomationId='btnSave']"))
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["controls"][0]["name"], "Save")
        self.assertNotIn("path", result["controls"][0])


@unittest.skipUnless(MCP_AVAILABLE, "MCP SDK is not installed")
class InputToolTests(unittest.TestCase):
    def setUp(self):
        self.tools = load_tools()
        self.keys_sent = []
        patcher_send = mock.patch("winuia.SendKey", side_effect=self.keys_sent.append)
        patcher_hotkey = mock.patch("winuia.Press_Hotkey", return_value=None)
        self.addCleanup(patcher_hotkey.stop)
        self.addCleanup(patcher_send.stop)
        patcher_send.start()
        patcher_hotkey.start()

    def _with_control(self, ctrl):
        from winuia.mcp.tools import actions
        patcher = mock.patch.object(actions, "resolve_path", return_value=ctrl)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_set_text_uses_value_pattern_and_verifies(self):
        ctrl = FakeControl(value_pattern=FakeValuePattern("old"))
        self._with_control(ctrl)
        result = json.loads(self.tools["set_text"](7, [0], "new value"))
        self.assertEqual(result["method"], "ValuePattern.SetValue")
        self.assertEqual(result["value"], "new value")
        self.assertTrue(result["verified"])
        self.assertEqual(self.keys_sent, [])

    def test_set_text_falls_back_when_value_pattern_is_a_noop(self):
        ctrl = FakeControl(value_pattern=FakeValuePattern("old", on_set=lambda p, t: True))
        self._with_control(ctrl)
        result = json.loads(self.tools["set_text"](7, [0], "typed by keyboard"))
        self.assertEqual(result["method"], "focus_and_send_keys")
        self.assertEqual(self.keys_sent, ["typed by keyboard"])
        self.assertEqual(ctrl.focus_calls, 1)

    def test_set_text_uses_legacy_pattern_before_typing(self):
        ctrl = FakeControl(legacy_pattern=FakeLegacyPattern("old"))
        self._with_control(ctrl)
        result = json.loads(self.tools["set_text"](7, [0], "legacy value"))
        self.assertEqual(result["method"], "LegacyIAccessiblePattern.SetValue")
        self.assertEqual(self.keys_sent, [])

    def test_set_text_can_clear_a_field(self):
        ctrl = FakeControl(value_pattern=FakeValuePattern("text"))
        self._with_control(ctrl)
        result = json.loads(self.tools["set_text"](7, [0], ""))
        self.assertTrue(result["verified"])
        self.assertEqual(result["value"], "")

    def test_set_text_refuses_on_identity_mismatch(self):
        ctrl = FakeControl(name="Delete account", value_pattern=FakeValuePattern(""))
        self._with_control(ctrl)
        result = json.loads(self.tools["set_text"](7, [0], "x", "Save"))
        self.assertFalse(result["ok"])
        self.assertEqual(self.keys_sent, [])

    def test_set_text_reports_unverifiable_controls(self):
        ctrl = FakeControl()
        self._with_control(ctrl)
        result = json.loads(self.tools["set_text"](7, [0], "anything"))
        self.assertIsNone(result["verified"])
        self.assertEqual(result["method"], "focus_and_send_keys")

    def test_click_control_by_xpath_refuses_ambiguous_matches(self):
        from winuia.mcp.tools import actions
        engine = mock.Mock()
        engine.find_all.return_value = [FakeControl("One"), FakeControl("Two")]
        with mock.patch.object(actions, "get_uia_window", return_value="root"), \
                mock.patch("winuia.UIXPath", return_value=engine):
            result = json.loads(self.tools["click_control_by_xpath"](
                7, "//Button[@Name='Save']"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["match_count"], 2)

    def test_click_control_by_xpath_clicks_one_verified_match(self):
        from winuia.mcp.tools import actions
        ctrl = FakeControl(name="Save", automation_id="btnSave")
        engine = mock.Mock()
        engine.find_all.return_value = [ctrl]
        with mock.patch.object(actions, "get_uia_window", return_value="root"), \
                mock.patch("winuia.UIXPath", return_value=engine):
            result = json.loads(self.tools["click_control_by_xpath"](
                7, "//Button[@AutomationId='btnSave']",
                expect_name="Save", expect_automation_id="btnSave"))
        self.assertTrue(result["ok"])
        self.assertTrue(ctrl.clicked)

    def test_send_keys_requires_the_foreground_window(self):
        window = FakeWindow()
        with mock.patch("winuia.mcp.tools.actions.get_window_by_hwnd", return_value=window), \
                mock.patch("winuia.GetForegroundWindow", return_value=1234):
            result = json.loads(self.tools["send_keys"](7, "{Enter}"))
        self.assertFalse(result["ok"])
        self.assertEqual(self.keys_sent, [])

    def test_send_keys_blocks_risky_shortcuts(self):
        window = FakeWindow()
        with mock.patch("winuia.mcp.tools.actions.get_window_by_hwnd", return_value=window), \
                mock.patch("winuia.GetForegroundWindow", return_value=7):
            blocked = json.loads(self.tools["send_keys"](7, "{Alt}{F4}"))
            allowed = json.loads(self.tools["send_keys"](7, "{Alt}{F4}", confirm_risky=True))
        self.assertFalse(blocked["ok"])
        self.assertTrue(allowed["ok"])
        self.assertEqual(self.keys_sent, ["{Alt}{F4}"])

    def test_send_keys_sends_when_the_target_holds_focus(self):
        window = FakeWindow()
        with mock.patch("winuia.mcp.tools.actions.get_window_by_hwnd", return_value=window), \
                mock.patch("winuia.GetForegroundWindow", return_value=7):
            result = json.loads(self.tools["send_keys"](7, "hello"))
        self.assertTrue(result["ok"])
        self.assertFalse(result["verified"])
        self.assertEqual(self.keys_sent, ["hello"])

    def test_click_coordinates_translates_window_relative_points(self):
        window = FakeWindow()
        with mock.patch("winuia.mcp.tools.actions.get_window_by_hwnd", return_value=window):
            result = json.loads(self.tools["click_coordinates"](7, 10, 20))
        self.assertTrue(result["ok"])
        self.assertEqual(window.clicks, [(110, 220)])

    def test_click_coordinates_rejects_points_outside_the_window(self):
        window = FakeWindow()
        with mock.patch("winuia.mcp.tools.actions.get_window_by_hwnd", return_value=window):
            result = json.loads(self.tools["click_coordinates"](7, 500, 0))
        self.assertFalse(result["ok"])
        self.assertEqual(window.clicks, [])


@unittest.skipUnless(MCP_AVAILABLE, "MCP SDK is not installed")
class WindowStateTests(unittest.TestCase):
    def setUp(self):
        self.tools = load_tools()
        self.window = FakeWindow()
        patcher = mock.patch("winuia.mcp.tools.windows.get_window_by_hwnd",
                             return_value=self.window)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_minimize_verifies_state_even_when_the_call_reports_no_change(self):
        already_minimized = FakeWindow(minimized=True)
        with mock.patch("winuia.mcp.tools.windows.get_window_by_hwnd",
                        return_value=already_minimized):
            result = json.loads(self.tools["set_window_state"](7, "minimize"))
        self.assertTrue(result["verified"])
        self.assertFalse(result["ok"])
        self.assertTrue(result["already_in_state"])
        self.assertTrue(result["minimized"])

    def test_minimize_on_a_normal_window_reports_success(self):
        result = json.loads(self.tools["set_window_state"](7, "minimize"))
        self.assertTrue(result["ok"])
        self.assertTrue(result["verified"])
        self.assertNotIn("already_in_state", result)

    def test_maximize_and_restore_verify_state(self):
        maximized = json.loads(self.tools["set_window_state"](7, "maximize"))
        self.assertTrue(maximized["verified"])
        restored = json.loads(self.tools["set_window_state"](7, "restore"))
        self.assertTrue(restored["verified"])

    def test_hide_and_show_follow_visibility(self):
        hidden = json.loads(self.tools["set_window_state"](7, "hide"))
        self.assertTrue(hidden["verified"])
        shown = json.loads(self.tools["set_window_state"](7, "show"))
        self.assertTrue(shown["verified"])

    def test_unknown_state_is_rejected(self):
        result = json.loads(self.tools["set_window_state"](7, "explode"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "ValueError")

    def test_close_reports_whether_the_window_went_away(self):
        still_open = json.loads(self.tools["close_window"](7))
        self.assertFalse(still_open["verified"])
        with mock.patch("winuia.mcp.tools.windows.get_window_by_hwnd",
                        return_value=FakeWindow(exists=False)):
            closed = json.loads(self.tools["close_window"](7))
        self.assertTrue(closed["verified"])
        self.assertTrue(closed["window_closed"])

    def test_get_window_info_includes_state_and_bounds(self):
        result = json.loads(self.tools["get_window_info"](7))
        self.assertTrue(result["found"])
        self.assertEqual(result["window"]["hwnd"], 7)
        self.assertEqual(result["window"]["rect"], [100, 200, 400, 500])
        self.assertFalse(result["window"]["minimized"])

    def test_move_resize_reports_the_observed_rectangle(self):
        result = json.loads(self.tools["move_resize_window"](7, 10, 20, 640, 480))
        self.assertTrue(result["ok"])
        self.assertTrue(result["verified"])
        self.assertEqual(result["actual_rect"], [10, 20, 650, 500])


@unittest.skipUnless(MCP_AVAILABLE, "MCP SDK is not installed")
class WaitToolTests(unittest.TestCase):
    def setUp(self):
        self.tools = load_tools()

    def test_wait_for_control_returns_the_match(self):
        from winuia.mcp.tools import elements
        found = {"count": 1, "controls": [{"path": [1], "name": "Save"}]}
        with mock.patch.object(elements, "get_uia_window", return_value="root"), \
                mock.patch.object(elements, "_find_controls", return_value=found):
            result = json.loads(self.tools["wait_for_control"](7, name="Save", timeout=1.0))
        self.assertTrue(result["found"])
        self.assertEqual(result["attempts"], 1)

    def test_wait_for_control_timeout_is_not_an_error(self):
        from winuia.mcp.tools import elements
        empty = {"count": 0, "controls": [], "limit_reached": False,
                 "depth_limit_reached": False}
        with mock.patch.object(elements, "get_uia_window", return_value="root"), \
                mock.patch.object(elements, "_find_controls", return_value=empty):
            result = json.loads(self.tools["wait_for_control"](7, name="Save",
                                                               timeout=0.3, interval=0.1))
        self.assertFalse(result["found"])
        self.assertNotIn("ok", result)
        self.assertGreaterEqual(result["attempts"], 1)

    def test_wait_for_control_reports_a_failing_lookup_as_an_error(self):
        from winuia.mcp.tools import elements
        with mock.patch.object(elements, "get_uia_window",
                               side_effect=LookupError("Window handle 7 does not exist")):
            result = json.loads(self.tools["wait_for_control"](7, name="Save",
                                                              timeout=0.2, interval=0.1))
        self.assertFalse(result["ok"])
        self.assertIn("kept failing", result["error"])

    def test_wait_for_control_requires_a_filter(self):
        result = json.loads(self.tools["wait_for_control"](7, timeout=0.2))
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "ValueError")

    def test_wait_for_window_timeout_is_reported(self):
        with mock.patch("winuia.NonUIAWindow.find_one", return_value=None):
            result = json.loads(self.tools["wait_for_window"](title="Nope", timeout=0.2,
                                                              interval=0.1))
        self.assertFalse(result["found"])
        self.assertGreaterEqual(result["attempts"], 1)

    def test_wait_for_window_reports_a_failing_lookup(self):
        with mock.patch("winuia.NonUIAWindow.find_one", side_effect=RuntimeError("enumeration failed")):
            result = json.loads(self.tools["wait_for_window"](title="Nope", timeout=0.2,
                                                              interval=0.1))
        self.assertFalse(result["ok"])
        self.assertIn("kept failing", result["error"])

    def test_wait_for_property_returns_the_matching_value(self):
        from winuia import PropertyId
        from winuia.mcp.tools import elements
        ctrl = mock.Mock()
        ctrl.GetPropertyValue.return_value = "ready"
        with mock.patch.object(elements, "resolve_path", return_value=ctrl):
            result = json.loads(self.tools["wait_for_property"](
                7, [0], PropertyId.NameProperty, expected_value="ready", timeout=0.2))
        self.assertTrue(result["found"])
        self.assertEqual(result["value"], "ready")
        self.assertEqual(result["attempts"], 1)

    def test_wait_for_property_rejects_an_invalid_property_id(self):
        result = json.loads(self.tools["wait_for_property"](
            7, [0], 1, expected_value="ready"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "ValueError")


@unittest.skipUnless(MCP_AVAILABLE, "MCP SDK is not installed")
class BrowserAndVisualTests(unittest.TestCase):
    def setUp(self):
        self.tools = load_tools()

    def test_private_hosts_are_refused_by_default(self):
        result = json.loads(self.tools["browser_navigate"]("http://127.0.0.1:8080/admin"))
        self.assertFalse(result["ok"])
        self.assertIn("private", result["error"])

    def test_private_hosts_can_be_allowed_explicitly(self):
        from winuia.mcp.tools import browser
        facade = mock.Mock()
        facade.Navigate.return_value = True
        facade.GetCurrentUrl.return_value = "http://localhost:8080/"
        with mock.patch.object(browser, "_browser", return_value=facade):
            result = json.loads(self.tools["browser_navigate"](
                "http://localhost:8080/", allow_private=True))
        self.assertTrue(result["ok"])
        facade.Navigate.assert_called_once()

    def test_browser_state_reads_url_title_and_document(self):
        from winuia.mcp.tools import browser
        facade = mock.Mock()
        facade.GetCurrentUrl.return_value = "https://example.com/"
        facade.window.Name = "Example"
        facade.GetCurrentDocument.return_value = object()
        with mock.patch.object(browser, "_browser", return_value=facade):
            result = json.loads(self.tools["browser_state"]())
        self.assertEqual(result["current_url"], "https://example.com/")
        self.assertEqual(result["title"], "Example")
        self.assertTrue(result["document_exists"])

    def test_browser_tab_navigation_tools_call_the_facade(self):
        from winuia.mcp.tools import browser
        facade = mock.Mock()
        facade.GetCurrentUrl.return_value = "https://example.com/"
        facade.Back.return_value = True
        facade.Forward.return_value = True
        facade.Reload.return_value = True
        facade.SwitchToTabByName.return_value = True
        facade.NewTab.return_value = True
        with mock.patch.object(browser, "_browser", return_value=facade):
            back = json.loads(self.tools["browser_back"](timeout=2))
            forward = json.loads(self.tools["browser_forward"](timeout=2))
            reloaded = json.loads(self.tools["browser_reload"](timeout=2))
            selected = json.loads(self.tools["browser_select_tab"](index=1))
            opened = json.loads(self.tools["browser_new_tab"]())
        self.assertTrue(back["ok"])
        self.assertTrue(forward["ok"])
        self.assertTrue(reloaded["ok"])
        self.assertTrue(selected["ok"])
        self.assertTrue(opened["ok"])
        facade.SwitchToTabByName.assert_called_once_with(1)

    def test_browser_close_and_javascript_require_explicit_confirmation(self):
        close = json.loads(self.tools["browser_close_tab"](index=0))
        execute = json.loads(self.tools["browser_execute_javascript"]("1 + 1"))
        self.assertFalse(close["ok"])
        self.assertFalse(execute["ok"])
        self.assertIn("confirm", close["error"])
        self.assertIn("confirm", execute["error"])

    def test_page_text_reports_truncation_from_the_clamped_limit(self):
        from winuia.mcp.tools import browser
        facade = mock.Mock()
        facade.GetAllText.return_value = "x" * 500
        facade.GetCurrentUrl.return_value = "https://example.com"
        with mock.patch.object(browser, "_browser", return_value=facade):
            short = json.loads(self.tools["browser_page_text"]("chrome", "", 200))
            long = json.loads(self.tools["browser_page_text"]("chrome", "", 50000))
        self.assertTrue(short["truncated"])
        self.assertEqual(len(short["text"]), 200)
        self.assertFalse(long["truncated"])

    def test_ocr_with_no_match_returns_an_empty_list(self):
        window = FakeWindow()
        window.find_text = lambda text, **kwargs: None
        with mock.patch("winuia.mcp.tools.visual.get_window_by_hwnd", return_value=window):
            result = json.loads(self.tools["ocr_find_text"](7, "nothing here"))
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["results"], [])

    def test_click_image_rejects_a_missing_template(self):
        result = json.loads(self.tools["click_image"](7, "definitely-missing.png"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "FileNotFoundError")

    def test_screenshot_can_return_image_content(self):
        window = FakeWindow()

        def fake_screenshot(path, **kwargs):
            with open(path, "wb") as handle:
                handle.write(b"\x89PNG\r\n\x1a\n")
            return True

        window.screenshot = fake_screenshot
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "shot.png")
            with mock.patch("winuia.mcp.tools.visual.get_window_by_hwnd", return_value=window):
                as_text = json.loads(self.tools["take_screenshot"](7, target))
                as_image = self.tools["take_screenshot"](7, target, True)
        self.assertTrue(as_text["ok"])
        self.assertEqual(getattr(as_image, "type", None), "image")
        # mcp 1.x exposes mimeType, mcp 2.x exposes mime_type.
        mime_type = getattr(as_image, "mimeType", None) or getattr(as_image, "mime_type", None)
        self.assertEqual(mime_type, "image/png")

    def test_find_and_wait_image_return_screen_coordinates(self):
        window = FakeWindow()
        window.find_image = lambda path, **kwargs: (110, 220, 30, 40, 0.95)
        window.wait_image = lambda path, **kwargs: (120, 230, 30, 40, 0.97)
        with tempfile.NamedTemporaryFile(suffix=".png") as template:
            with mock.patch("winuia.mcp.tools.visual.get_window_by_hwnd", return_value=window):
                found = json.loads(self.tools["find_image"](7, template.name))
                waited = json.loads(self.tools["wait_image"](
                    7, template.name, timeout=1.0, interval=0.1))
        self.assertTrue(found["found"])
        self.assertEqual(found["screen_center"], [125, 240])
        self.assertTrue(waited["found"])
        self.assertEqual(waited["screen_center"], [135, 250])

    def test_capture_region_saves_a_window_relative_crop(self):
        from winuia.mcp.tools import visual

        class FakeBitmap:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def ToFile(self, path):
                with open(path, "wb") as handle:
                    handle.write(b"\x89PNG\r\n\x1a\n")
                return True

        captured = []

        def fake_capture(left, top, width, height):
            captured.append((left, top, width, height))
            return FakeBitmap()

        window = FakeWindow()
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "region.png")
            with mock.patch("winuia.mcp.tools.visual.get_window_by_hwnd", return_value=window), \
                    mock.patch("winuia.winuia._CaptureScreenRegionToBitmap",
                               side_effect=fake_capture):
                result = json.loads(self.tools["capture_region"](
                    7, 10, 20, 100, 50, target))
        self.assertTrue(result["ok"])
        self.assertEqual(result["window_relative_rect"], [10, 20, 100, 50])
        self.assertEqual(captured, [(110, 220, 100, 50)])


class InstallerTests(unittest.TestCase):
    """The installer must never delete a user's skill directory silently."""

    def _make_source(self, root: Path) -> Path:
        source = root / "skills"
        skill = source / "winuia-demo"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: winuia-demo\n---\n", encoding="utf-8")
        return source

    def test_existing_skill_directories_are_kept_without_force(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._make_source(root)
            dest = root / "dest"
            existing = dest / "winuia-demo"
            existing.mkdir(parents=True)
            (existing / "SKILL.md").write_text("user edits", encoding="utf-8")
            (existing / "my-notes.md").write_text("do not delete", encoding="utf-8")

            installed, skipped, backups = install_codex._install_skills(source, dest, force=False)

            self.assertEqual(installed, [])
            self.assertEqual(len(skipped), 1)
            self.assertEqual(backups, [])
            self.assertTrue((existing / "my-notes.md").is_file())
            self.assertEqual((existing / "SKILL.md").read_text(encoding="utf-8"), "user edits")

    def test_force_backs_up_before_replacing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self._make_source(root)
            dest = root / "dest"
            existing = dest / "winuia-demo"
            existing.mkdir(parents=True)
            (existing / "SKILL.md").write_text("user edits", encoding="utf-8")

            installed, skipped, backups = install_codex._install_skills(source, dest, force=True)

            self.assertEqual(len(installed), 1)
            self.assertEqual(skipped, [])
            self.assertEqual(len(backups), 1)
            self.assertTrue(Path(backups[0]).is_dir())
            self.assertEqual(Path(backups[0], "SKILL.md").read_text(encoding="utf-8"),
                             "user edits")
            self.assertIn("winuia-demo", Path(installed[0], "SKILL.md").read_text(encoding="utf-8"))

    def test_skills_dir_defaults_to_the_codex_folder(self):
        self.assertEqual(install_codex.DEFAULT_SKILLS_DIR,
                         Path.home() / ".codex" / "skills")

    def test_mcp_config_is_appended_once_and_kept_valid(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "config.toml"
            config.write_text('model = "x"\n\n[desktop]\nfollowUpQueueMode = "queue"',
                              encoding="utf-8")

            changed, message, backup = install_codex._write_mcp_config(
                config, r"D:\python\python.exe")

            self.assertTrue(changed)
            self.assertEqual(message, "configured")
            self.assertTrue(backup and Path(backup).is_file())
            text = config.read_text(encoding="utf-8")
            self.assertIn(install_codex.SERVER_SECTION, text)
            self.assertIn('args = ["-m", "winuia.mcp.server"]', text)
            self.assertIn(r'command = "D:\\python\\python.exe"', text)
            try:
                import tomllib
            except ImportError:
                pass
            else:
                parsed = tomllib.loads(text)
                self.assertEqual(parsed["mcp_servers"]["winuia-auto"]["args"],
                                 ["-m", "winuia.mcp.server"])
                self.assertEqual(parsed["desktop"]["followUpQueueMode"], "queue")

            again, message, _ = install_codex._write_mcp_config(config, r"D:\python\python.exe")
            self.assertFalse(again)
            self.assertEqual(message, "already configured")
            self.assertEqual(config.read_text(encoding="utf-8").count(
                install_codex.SERVER_SECTION), 1)


class SkillConsistencyTests(unittest.TestCase):
    """Skill documents must stay in sync with the registered MCP tools."""

    # Parameter and result-field names that legitimately appear in backticks.
    KNOWN_NON_TOOL_TOKENS = {
        "max_depth", "max_nodes", "automation_id", "control_type", "expect_name",
        "expect_automation_id", "confirm_risky", "allow_private", "return_image",
        "budget_truncated", "error_type", "property_errors", "skipped_unreadable",
        "hwnd", "save_path", "image_path", "keys_or_text", "visible_only", "max_chars",
        "budget_chars", "poll_errors", "already_in_state", "window_closed",
        "limit_reached", "depth_limit_reached", "actual_rect", "foreground_hwnd",
        "ignore_case", "min_score", "screen_center", "screen_rect",
        "window_relative_rect", "confirm_close", "confirm_javascript",
    }

    def _skill_files(self):
        return sorted((REPO_ROOT / "winuia" / "skills").glob("*/SKILL.md"))

    def test_registered_tools_are_documented(self):
        if not MCP_AVAILABLE:
            self.skipTest("MCP SDK is not installed")
        text = "\n".join(path.read_text(encoding="utf-8") for path in self._skill_files())
        documented = set(re.findall(r"`([a-z][a-z0-9_]+)`", text))
        missing = sorted(set(load_tools()) - documented)
        self.assertEqual(missing, [], "these tools are not mentioned in any SKILL.md")

    def test_skill_documents_do_not_reference_unknown_tools(self):
        if not MCP_AVAILABLE:
            self.skipTest("MCP SDK is not installed")
        registered = set(load_tools())
        unknown = set()
        for path in self._skill_files():
            for token in re.findall(r"`([a-z][a-z0-9_]+)`", path.read_text(encoding="utf-8")):
                if "_" not in token or token in registered or token in self.KNOWN_NON_TOOL_TOKENS:
                    continue
                unknown.add(token)
        self.assertEqual(sorted(unknown), [], "SKILL.md mentions tools that are not registered")


if __name__ == "__main__":
    unittest.main()
