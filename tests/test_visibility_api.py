import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from uiautomation import uiautomation as auto


class FakeRect:
    def __init__(self, left, top, right, bottom):
        self.left = left
        self.top = top
        self.right = right
        self.bottom = bottom

    def width(self):
        return self.right - self.left

    def height(self):
        return self.bottom - self.top


class FakeControl:
    def __init__(self, rect, parent=None, handle=0, process_id=0, offscreen=False):
        self.BoundingRectangle = rect
        self._parent = parent
        self.NativeWindowHandle = handle
        self.ProcessId = process_id
        self.IsOffscreen = offscreen

    def GetParentControl(self):
        return self._parent


class FakeScrollItemPattern:
    def __init__(self, calls):
        self.calls = calls

    def ScrollIntoView(self, waitTime=auto.OPERATION_WAIT_TIME):
        self.calls.append(('scroll_item', waitTime))
        return True


class ScrollableFakeControl(FakeControl):
    def __init__(self, rect, parent=None, handle=0, process_id=0, offscreen=False, scroll_item=None):
        super().__init__(rect, parent, handle, process_id, offscreen)
        self._scroll_item = scroll_item

    def GetScrollItemPattern(self):
        return self._scroll_item


class FakeScrollPattern:
    def __init__(self, calls):
        self.calls = calls

    def Scroll(self, horizontalAmount, verticalAmount, waitTime=auto.OPERATION_WAIT_TIME):
        self.calls.append(('scroll_pattern', horizontalAmount, verticalAmount, waitTime))
        return True


class AncestorScrollableFakeControl(ScrollableFakeControl):
    def __init__(self, rect, parent=None, handle=0, process_id=0, offscreen=False, scroll_item=None, scroll_pattern=None):
        super().__init__(rect, parent, handle, process_id, offscreen, scroll_item)
        self._scroll_pattern = scroll_pattern

    def GetScrollPattern(self):
        return self._scroll_pattern


class VisibilityApiTest(unittest.TestCase):
    class Patch:
        def __init__(self, name, value):
            self.name = name
            self.value = value
            self.original = getattr(auto, name)

        def __enter__(self):
            setattr(auto, self.name, self.value)

        def __exit__(self, exc_type, exc, tb):
            setattr(auto, self.name, self.original)

    def test_rect_intersects_virtual_screen(self):
        control = FakeControl(FakeRect(10, 10, 100, 100))
        virtual = FakeRect(0, 0, 1920, 1080)

        self.assertTrue(auto._ControlIntersectsRect(control, virtual))

    def test_empty_rect_is_not_visible(self):
        control = FakeControl(FakeRect(10, 10, 10, 100))
        virtual = FakeRect(0, 0, 1920, 1080)

        self.assertFalse(auto._ControlIntersectsRect(control, virtual))

    def test_find_top_level_window_walks_ancestors_for_native_handle(self):
        window = FakeControl(FakeRect(0, 0, 500, 500), handle=1234)
        child = FakeControl(FakeRect(10, 10, 20, 20), parent=window)

        self.assertIs(auto._FindTopLevelNativeWindow(child), window)

    def test_activate_native_window_restores_and_foregrounds_window(self):
        calls = []

        with self.Patch('ShowWindow', lambda handle, cmd: calls.append(('show', handle, cmd)) or True), \
             self.Patch('SetForegroundWindow', lambda handle: calls.append(('foreground', handle)) or True):
            self.assertTrue(auto.ActivateNativeWindow(1234, waitTime=0))

        self.assertEqual(calls[0][0], 'show')
        self.assertEqual(calls[0][1], 1234)
        self.assertIn(('foreground', 1234), calls)

    def test_control_get_top_level_window_returns_window_with_handle(self):
        window = FakeControl(FakeRect(0, 0, 500, 500), handle=1234)
        child = FakeControl(FakeRect(10, 10, 20, 20), parent=window)

        self.assertIs(auto.Control.GetTopLevelWindow(child), window)

    def test_ensure_control_visible_uses_scroll_item_pattern(self):
        calls = []
        visibility = [False, True]
        control = ScrollableFakeControl(
            FakeRect(10, 10, 100, 100),
            scroll_item=FakeScrollItemPattern(calls),
        )

        with self.Patch('_IsControlOnScreen', lambda current, margin=2: visibility.pop(0)):
            self.assertTrue(auto.EnsureControlVisible(control, activateWindow=False, waitTime=0))

        self.assertEqual(calls, [('scroll_item', 0.05)])

    def test_ensure_control_visible_scrolls_ancestor_when_child_below_viewport(self):
        calls = []
        parent = AncestorScrollableFakeControl(
            FakeRect(0, 0, 200, 200),
            scroll_pattern=FakeScrollPattern(calls),
        )
        child = AncestorScrollableFakeControl(FakeRect(0, 300, 100, 360), parent=parent)

        with self.Patch('_IsControlOnScreen', lambda current, margin=2: False), \
             self.Patch('MoveTo', lambda *args, **kwargs: None), \
             self.Patch('WheelUp', lambda *args, **kwargs: None), \
             self.Patch('WheelDown', lambda *args, **kwargs: None):
            auto.EnsureControlVisible(child, activateWindow=False, waitTime=0, maxSteps=1)

        self.assertTrue(any(call[0] == 'scroll_pattern' for call in calls))

    def test_control_inside_ancestor_viewport_requires_each_ancestor_to_contain_center(self):
        grand_parent = AncestorScrollableFakeControl(FakeRect(0, 0, 500, 500))
        parent = AncestorScrollableFakeControl(FakeRect(0, 0, 200, 200), parent=grand_parent)
        child = AncestorScrollableFakeControl(FakeRect(0, 300, 100, 360), parent=parent)

        with self.Patch('_IsControlOnScreen', lambda current, margin=2: True):
            self.assertFalse(auto._IsControlInsideAncestorViewport(child))

    def test_control_click_ensure_visible_uses_enhanced_visibility(self):
        calls = []

        class ClickFakeControl(auto.Control):
            def __init__(self):
                pass

            def EnsureVisible(self, activateWindow=True, waitTime=auto.OPERATION_WAIT_TIME):
                calls.append(('ensure', activateWindow, waitTime))
                return True

            def MoveCursorToInnerPos(self, *args, **kwargs):
                return (10, 20)

            def IsClickable(self, *args, **kwargs):
                return True

        with self.Patch('SetCursorPos', lambda x, y: None), \
             self.Patch('_SendMouseButtonClick', lambda down, up, holdTime=None: 2), \
             self.Patch('time', type('FakeTime', (), {'sleep': staticmethod(lambda seconds: None)})):
            ClickFakeControl().Click(ensureVisible=True, waitTime=0)

        self.assertTrue(calls)


if __name__ == '__main__':
    unittest.main()
