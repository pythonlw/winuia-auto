import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from uiautomation import uiautomation as auto


class FakeUser32:
    def __init__(self):
        self.handles = [101, 102, 103, 104]
        self.visible_handles = {101, 103, 104}
        self.owned_handles = {104}

    def EnumWindows(self, callback, lparam):
        for handle in self.handles:
            if not callback(handle, lparam):
                break
        return True

    def IsWindow(self, handle):
        return handle != 102

    def IsWindowVisible(self, handle):
        return handle in self.visible_handles

    def GetWindow(self, handle, command):
        return 999 if handle in self.owned_handles else 0


class TopLevelWindowsApiTest(unittest.TestCase):
    def test_get_top_level_window_handles_filters_invalid_and_hidden_windows(self):
        user32 = FakeUser32()

        with mock.patch.object(auto, '_user32', user32, create=True):
            handles = auto.GetTopLevelWindowHandles()

        self.assertEqual(handles, [101, 103, 104])

    def test_get_top_level_window_handles_can_exclude_owned_windows(self):
        user32 = FakeUser32()

        with mock.patch.object(auto, '_user32', user32, create=True):
            handles = auto.GetTopLevelWindowHandles(includeOwned=False)

        self.assertEqual(handles, [101, 103])

    def test_get_top_level_controls_converts_enum_windows_handles_and_skips_failures(self):
        user32 = FakeUser32()
        first = object()
        third = object()

        def control_from_handle(handle):
            if handle == 101:
                return first
            if handle == 103:
                return third
            raise RuntimeError('provider unavailable')

        with mock.patch.object(auto, '_user32', user32, create=True), \
                mock.patch.object(auto, 'ControlFromHandle', side_effect=control_from_handle):
            controls = auto.GetTopLevelControls()

        self.assertEqual(controls, [first, third])


if __name__ == '__main__':
    unittest.main()
