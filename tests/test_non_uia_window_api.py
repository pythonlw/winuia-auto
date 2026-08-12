import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from uiautomation import uiautomation as auto
from uiautomation.enums import SW
from uiautomation.non_uia_window import NonUIAWindow

WM_CLOSE = 0x0010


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


class FakeBitmap:
    def __init__(self, saveResult=True):
        self.saveResult = saveResult
        self.savedPaths = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.closed = True
        return False

    def ToFile(self, savePath):
        self.savedPaths.append(savePath)
        return self.saveResult


class NonUIAWindowApiTest(unittest.TestCase):
    def setUp(self):
        self._isWindow = mock.patch(
            'uiautomation.non_uia_window.auto.IsWindow',
            return_value=True,
        )
        self._isWindow.start()

    def tearDown(self):
        self._isWindow.stop()

    def test_find_hwnd_returns_the_only_keyword_match(self):
        infos = [
            {'hwnd': 101, 'title': 'Document - App', 'className': 'AppWindow', 'processId': 10, 'visible': True},
            {'hwnd': 102, 'title': 'Console', 'className': 'ConsoleWindow', 'processId': 20, 'visible': True},
        ]

        with mock.patch('uiautomation.non_uia_window.auto.GetTopLevelWindowInfos', return_value=infos):
            hwnd = NonUIAWindow._find_hwnd('Document', 'App')

        self.assertEqual(hwnd, 101)

    def test_constructor_resolves_hwnd_from_class_name_keyword(self):
        infos = [
            {'hwnd': 101, 'title': 'Document - App', 'className': 'AppWindow', 'processId': 10, 'visible': True},
            {'hwnd': 102, 'title': 'Console', 'className': 'ConsoleWindow', 'processId': 20, 'visible': True},
        ]

        with mock.patch('uiautomation.non_uia_window.auto.GetTopLevelWindowInfos', return_value=infos):
            window = NonUIAWindow(class_name='App')

        self.assertEqual(window.hwnd, 101)

    def test_constructor_resolves_hwnd_when_class_and_title_keywords_match(self):
        infos = [
            {'hwnd': 101, 'title': 'Document - App', 'className': 'AppWindow', 'processId': 10, 'visible': True},
            {'hwnd': 102, 'title': 'Document - Other', 'className': 'OtherWindow', 'processId': 10, 'visible': True},
        ]

        with mock.patch('uiautomation.non_uia_window.auto.GetTopLevelWindowInfos', return_value=infos):
            window = NonUIAWindow(title_keyword='Document', class_name='App')

        self.assertEqual(window.hwnd, 101)

    def test_constructor_resolves_hwnd_from_title_keyword_without_class_name(self):
        infos = [
            {'hwnd': 101, 'title': 'Document - App', 'className': 'AppWindow', 'processId': 10, 'visible': True},
            {'hwnd': 102, 'title': 'Console', 'className': 'ConsoleWindow', 'processId': 20, 'visible': True},
        ]

        with mock.patch('uiautomation.non_uia_window.auto.GetTopLevelWindowInfos', return_value=infos):
            window = NonUIAWindow(title_keyword='Document')

        self.assertEqual(window.hwnd, 101)

    def test_constructor_resolves_hidden_window_from_title_keyword(self):
        infos = [
            {'hwnd': 101, 'title': 'Document - App', 'className': 'AppWindow', 'processId': 10, 'visible': False},
        ]

        with mock.patch('uiautomation.non_uia_window.auto.GetTopLevelWindowInfos',
                        return_value=infos) as get_infos:
            window = NonUIAWindow(title_keyword='Document')

        self.assertEqual(window.hwnd, 101)
        get_infos.assert_called_once_with(visibleOnly=False)

    def test_get_top_level_window_infos_includes_native_window_metadata(self):
        with mock.patch.object(auto, 'GetTopLevelWindowHandles', return_value=[101, 102]), \
                mock.patch.object(auto, 'GetWindowText', side_effect=['Editor', 'Console']), \
                mock.patch.object(auto, 'GetWindowClassName', side_effect=['EditorWindow', 'ConsoleWindow']), \
                mock.patch.object(auto, 'GetWindowProcessId', side_effect=[10, 20]), \
                mock.patch.object(auto, 'IsWindowVisible', side_effect=[True, False]):
            infos = auto.GetTopLevelWindowInfos(visibleOnly=False)

        self.assertEqual(
            infos,
            [
                {
                    'hwnd': 101,
                    'title': 'Editor',
                    'className': 'EditorWindow',
                    'processId': 10,
                    'visible': True,
                },
                {
                    'hwnd': 102,
                    'title': 'Console',
                    'className': 'ConsoleWindow',
                    'processId': 20,
                    'visible': False,
                },
            ],
        )

    def test_restore_returns_true_when_show_window_restores_a_hidden_window(self):
        window = NonUIAWindow(101)

        with mock.patch('uiautomation.non_uia_window.auto.ShowWindow', return_value=False), \
                mock.patch.object(window, '_update_rect'), \
                mock.patch.object(window, 'exists', return_value=True), \
                mock.patch.object(window, 'is_visible', return_value=True):
            self.assertTrue(window.restore())

    def test_find_all_filters_by_title_class_process_and_visibility(self):
        infos = [
            {'hwnd': 101, 'title': 'Document - App', 'className': 'AppWindow', 'processId': 10, 'visible': True},
            {'hwnd': 102, 'title': 'Document - App', 'className': 'OtherWindow', 'processId': 10, 'visible': True},
            {'hwnd': 103, 'title': 'Document - App', 'className': 'AppWindow', 'processId': 20, 'visible': False},
        ]

        with mock.patch('uiautomation.non_uia_window.auto.GetTopLevelWindowInfos', return_value=infos):
            windows = NonUIAWindow.find_all(
                title='Document - App',
                className='AppWindow',
                processId=10,
            )

        self.assertEqual([window.hwnd for window in windows], [101])

    def test_find_one_rejects_ambiguous_matches(self):
        infos = [
            {'hwnd': 101, 'title': 'Document - App', 'className': 'AppWindow', 'processId': 10, 'visible': True},
            {'hwnd': 102, 'title': 'Document - App', 'className': 'AppWindow', 'processId': 10, 'visible': True},
        ]

        with mock.patch('uiautomation.non_uia_window.auto.GetTopLevelWindowInfos', return_value=infos):
            with self.assertRaisesRegex(LookupError, '(?i)multiple'):
                NonUIAWindow.find_one(title='Document - App')

    def test_from_handle_rejects_invalid_window_handle(self):
        with mock.patch('uiautomation.non_uia_window.auto.IsWindow', return_value=False):
            with self.assertRaisesRegex(ValueError, 'valid window handle'):
                NonUIAWindow.from_handle(999)

    def test_window_management_methods_use_native_functions(self):
        window = NonUIAWindow(101)

        with mock.patch('uiautomation.non_uia_window.auto.ActivateNativeWindow', return_value=True) as activate, \
                mock.patch('uiautomation.non_uia_window.auto.ShowWindow', return_value=True) as show, \
                mock.patch('uiautomation.non_uia_window.auto.MoveWindow', return_value=True) as move, \
                mock.patch('uiautomation.non_uia_window.auto.SetWindowTopmost', return_value=True) as topmost, \
                mock.patch('uiautomation.non_uia_window.auto.PostMessage', return_value=True) as post, \
                mock.patch('uiautomation.non_uia_window.auto.IsWindowVisible',
                           side_effect=[False, True]):
            self.assertTrue(window.activate(waitTime=0))
            self.assertTrue(window.hide())
            self.assertTrue(window.restore())
            self.assertTrue(window.minimize())
            self.assertTrue(window.maximize())
            self.assertTrue(window.move_resize(10, 20, 300, 200))
            self.assertTrue(window.set_topmost(True))
            self.assertTrue(window.close())

        activate.assert_called_once_with(101, 0)
        self.assertEqual(
            [call.args for call in show.call_args_list],
            [
                (101, SW.Hide),
                (101, SW.Restore),
                (101, SW.Minimize),
                (101, SW.Maximize),
            ],
        )
        move.assert_called_once_with(101, 10, 20, 300, 200, 1)
        topmost.assert_called_once_with(101, True)
        post.assert_called_once_with(101, WM_CLOSE, 0, 0)

    def test_can_manage_native_window_rejects_higher_integrity_target(self):
        canManage = getattr(auto, 'CanManageNativeWindow', None)
        self.assertIsNotNone(canManage)
        if canManage is None:
            return
        with mock.patch.object(auto, 'GetWindowProcessId', return_value=200), \
                mock.patch.object(auto, 'GetProcessIntegrityLevel',
                                  side_effect=[0x2000, 0x3000], create=True):
            self.assertFalse(canManage(101))

    def test_restore_raises_when_target_has_higher_integrity(self):
        window = NonUIAWindow(101)

        with mock.patch('uiautomation.non_uia_window.auto.CanManageNativeWindow',
                        return_value=False, create=True), \
                mock.patch('uiautomation.non_uia_window.auto.ShowWindow') as show:
            with self.assertRaisesRegex(PermissionError, 'administrator'):
                window.restore()

        show.assert_not_called()

    def test_show_uses_resulting_visibility_instead_of_showwindow_return_value(self):
        window = NonUIAWindow(101)

        with mock.patch('uiautomation.non_uia_window.auto.CanManageNativeWindow',
                        return_value=True, create=True), \
                mock.patch('uiautomation.non_uia_window.auto.ShowWindow',
                           return_value=False) as show, \
                mock.patch('uiautomation.non_uia_window.auto.IsWindowVisible',
                           return_value=True):
            self.assertTrue(window.show())

        show.assert_called_once_with(101, SW.Show)

    def test_hide_returns_false_when_application_destroys_the_window(self):
        window = NonUIAWindow(101)

        with mock.patch('uiautomation.non_uia_window.auto.CanManageNativeWindow',
                        return_value=True), \
                mock.patch('uiautomation.non_uia_window.auto.ShowWindow',
                           return_value=True), \
                mock.patch('uiautomation.non_uia_window.auto.IsWindow',
                           return_value=False):
            self.assertFalse(window.hide())

    def test_set_topmost_returns_false_when_application_destroys_the_window(self):
        window = NonUIAWindow(101)

        with mock.patch('uiautomation.non_uia_window.auto.CanManageNativeWindow',
                        return_value=True), \
                mock.patch('uiautomation.non_uia_window.auto.SetWindowTopmost',
                           return_value=True), \
                mock.patch('uiautomation.non_uia_window.auto.IsWindow',
                           return_value=False):
            self.assertFalse(window.set_topmost(False))

    def test_terminate_process_tree_terminates_descendants_before_root(self):
        terminateTree = getattr(auto, 'TerminateProcessTree', None)
        self.assertIsNotNone(terminateTree)
        if terminateTree is None:
            return
        processes = [
            auto.ProcessInfo('root.exe', 100, 0),
            auto.ProcessInfo('child.exe', 200, 100),
            auto.ProcessInfo('grandchild.exe', 300, 200),
            auto.ProcessInfo('other.exe', 400, 0),
        ]

        with mock.patch.object(auto, 'GetProcesses', return_value=processes), \
                mock.patch.object(auto, 'TerminateProcess', return_value=True) as terminate:
            self.assertEqual(terminateTree(100), 3)

        self.assertEqual([call.args for call in terminate.call_args_list], [(300,), (200,), (100,)])

    def test_close_can_terminate_owning_process_tree_when_requested(self):
        window = NonUIAWindow(101)

        with mock.patch('uiautomation.non_uia_window.auto.CanManageNativeWindow',
                        return_value=True), \
                mock.patch('uiautomation.non_uia_window.auto.PostMessage',
                           return_value=True) as post, \
                mock.patch('uiautomation.non_uia_window.auto.GetWindowProcessId',
                           return_value=100), \
                mock.patch('uiautomation.non_uia_window.auto.TerminateProcessTree',
                           return_value=3, create=True) as terminate:
            try:
                result = window.close(terminateProcess=True, killProcessTree=True)
            except TypeError as ex:
                self.fail('close() must accept terminateProcess and killProcessTree: {}'.format(ex))

        self.assertTrue(result)
        post.assert_called_once_with(101, WM_CLOSE, 0, 0)
        terminate.assert_called_once_with(100)

    def test_relative_click_activates_window_and_uses_current_window_rect(self):
        window = NonUIAWindow(101)

        with mock.patch('uiautomation.non_uia_window.auto.ActivateNativeWindow', return_value=True) as activate, \
                mock.patch('uiautomation.non_uia_window.auto.GetWindowRect', return_value=FakeRect(100, 200, 500, 600)), \
                mock.patch('uiautomation.non_uia_window.auto.Click') as click:
            window.click(20, 30, waitTime=0)

        activate.assert_called_once_with(101, 0)
        click.assert_called_once_with(120, 230, 0)

    def test_relative_click_rejects_points_outside_window(self):
        window = NonUIAWindow(101)

        with mock.patch('uiautomation.non_uia_window.auto.GetWindowRect', return_value=FakeRect(100, 200, 500, 600)):
            with self.assertRaisesRegex(ValueError, 'outside'):
                window.click(400, 0)

    def test_keyboard_input_activates_window_before_sending(self):
        window = NonUIAWindow(101)
        calls = []

        with mock.patch('uiautomation.non_uia_window.auto.ActivateNativeWindow',
                        side_effect=lambda hwnd, waitTime: calls.append(('activate', hwnd, waitTime)) or True), \
                mock.patch('uiautomation.non_uia_window.auto.SendKeys',
                           side_effect=lambda text, **kwargs: calls.append(('keys', text, kwargs))), \
                mock.patch('uiautomation.non_uia_window.auto.Press_Hotkey',
                           side_effect=lambda *keys: calls.append(('hotkey', keys))):
            window.send_keys('hello', waitTime=0)
            window.press_hotkey('ctrl', 's', waitTime=0)

        self.assertEqual(calls[0], ('activate', 101, 0))
        self.assertEqual(calls[1][0:2], ('keys', 'hello'))
        self.assertEqual(calls[2], ('activate', 101, 0))
        self.assertEqual(calls[3], ('hotkey', ('ctrl', 's')))

    def test_capture_window_to_bitmap_falls_back_to_screen_region_when_print_window_fails(self):
        screenBitmap = FakeBitmap()

        with mock.patch.object(auto, 'IsWindow', return_value=True), \
                mock.patch.object(auto.Bitmap, 'FromWindowOffscreen', return_value=None) as offscreen, \
                mock.patch.object(auto, 'GetWindowRect', return_value=FakeRect(100, 200, 500, 600)), \
                mock.patch.object(auto, '_CaptureScreenRegionToBitmap', return_value=screenBitmap) as screen:
            result = auto.CaptureWindowToBitmap(101)

        self.assertIs(result, screenBitmap)
        offscreen.assert_called_once_with(101, fullContent=True)
        screen.assert_called_once_with(100, 200, 400, 400)

    def test_to_bitmap_and_screenshot_delegate_to_native_capture(self):
        window = NonUIAWindow(101)
        bitmap = FakeBitmap()

        with mock.patch('uiautomation.non_uia_window.auto.CaptureWindowToBitmap',
                        return_value=bitmap) as capture:
            self.assertIs(window.to_bitmap(), bitmap)
            self.assertTrue(window.screenshot('window.png'))

        self.assertEqual(
            capture.call_args_list,
            [
                mock.call(101, offscreen=True, fallbackToScreen=True, fullContent=True),
                mock.call(101, offscreen=True, fallbackToScreen=True, fullContent=True),
            ],
        )
        self.assertEqual(bitmap.savedPaths, ['window.png'])
        self.assertTrue(bitmap.closed)

    def test_find_image_limits_matching_to_current_window_region(self):
        window = NonUIAWindow(101)
        match = (140, 260, 20, 10, 0.97)

        with mock.patch('uiautomation.non_uia_window.auto.GetWindowRect',
                        return_value=FakeRect(100, 200, 500, 600)), \
                mock.patch('uiautomation.non_uia_window.auto.FindImageOnScreen',
                           return_value=match) as find:
            result = window.find_image(
                'save.png',
                confidence=0.8,
                grayscale=False,
                multiScale=True,
            )

        self.assertEqual(result, match)
        find.assert_called_once_with(
            'save.png',
            confidence=0.8,
            region=(100, 200, 400, 400),
            grayscale=False,
            multiScale=True,
            maxScaleDiff=0.3,
            scaleStep=0.05,
            scaleFactor=None,
        )

    def test_wait_image_limits_matching_to_current_window_region(self):
        window = NonUIAWindow(101)
        match = (140, 260, 20, 10, 0.97)

        with mock.patch('uiautomation.non_uia_window.auto.GetWindowRect',
                        return_value=FakeRect(100, 200, 500, 600)), \
                mock.patch('uiautomation.non_uia_window.auto.WaitImageAppear',
                           return_value=match) as wait:
            result = window.wait_image('save.png', timeout=3, interval=0.2)

        self.assertEqual(result, match)
        wait.assert_called_once_with(
            'save.png',
            timeout=3,
            interval=0.2,
            confidence=0.9,
            region=(100, 200, 400, 400),
            grayscale=True,
            multiScale=False,
            maxScaleDiff=0.3,
            scaleStep=0.05,
            scaleFactor=None,
        )

    def test_click_image_clicks_match_center_after_waiting(self):
        window = NonUIAWindow(101)

        with mock.patch.object(window, 'wait_image', return_value=(140, 260, 20, 10, 0.97)) as wait, \
                mock.patch.object(window, 'click_screen') as click:
            self.assertTrue(window.click_image('save.png', timeout=3, waitTime=0.1))

        wait.assert_called_once_with(
            'save.png',
            timeout=3,
            interval=auto.SEARCH_INTERVAL,
            confidence=0.9,
            grayscale=True,
            multiScale=False,
            maxScaleDiff=0.3,
            scaleStep=0.05,
            scaleFactor=None,
        )
        click.assert_called_once_with(150, 265, waitTime=0.1, activate=True)

    def test_click_image_returns_false_when_template_does_not_appear(self):
        window = NonUIAWindow(101)

        with mock.patch.object(window, 'wait_image', return_value=None), \
                mock.patch.object(window, 'click_screen') as click:
            self.assertFalse(window.click_image('save.png', timeout=0))

        click.assert_not_called()

    def test_ocr_bitmap_text_positions_uses_a_temporary_png_with_screen_offset(self):
        bitmap = FakeBitmap()
        expected = [{'text': 'OK', 'screen_center': (140, 260)}]

        with mock.patch.object(auto, 'OCRImageTextPositions', return_value=expected) as ocr:
            result = auto.OCRBitmapTextPositions(
                bitmap,
                text='OK',
                minScore=0.8,
                offset=(100, 200),
                ocr='shared-ocr',
            )

        self.assertEqual(result, expected)
        self.assertEqual(len(bitmap.savedPaths), 1)
        self.assertTrue(bitmap.savedPaths[0].endswith('.png'))
        ocr.assert_called_once_with(
            bitmap.savedPaths[0],
            text='OK',
            exact=False,
            regex=False,
            ignoreCase=False,
            minScore=0.8,
            offset=(100, 200),
            ocr='shared-ocr',
            ocrArgs=None,
            predictArgs=None,
        )

    def test_find_text_uses_window_bitmap_and_offsets_ocr_coordinates(self):
        window = NonUIAWindow(101)
        bitmap = FakeBitmap()
        expected = [{'text': 'OK', 'screen_center': (140, 260)}]

        with mock.patch('uiautomation.non_uia_window.auto.GetWindowRect',
                        return_value=FakeRect(100, 200, 500, 600)), \
                mock.patch.object(window, 'to_bitmap', return_value=bitmap), \
                mock.patch('uiautomation.non_uia_window.auto.OCRBitmapTextPositions',
                           return_value=expected) as ocr:
            result = window.find_text('OK', minScore=0.8, ocr='shared-ocr')

        self.assertEqual(result, expected)
        ocr.assert_called_once_with(
            bitmap,
            text='OK',
            exact=False,
            regex=False,
            ignoreCase=False,
            minScore=0.8,
            offset=(100, 200),
            ocr='shared-ocr',
            ocrArgs=None,
            predictArgs=None,
        )
        self.assertTrue(bitmap.closed)

    def test_click_text_revalidates_ocr_result_with_window_screen_click(self):
        window = NonUIAWindow(101)
        matches = [
            {'text': 'Cancel', 'screen_center': (150, 270)},
            {'text': 'OK', 'screen_center': (250, 270)},
        ]

        with mock.patch.object(window, 'ocr_text_positions', return_value=matches) as positions, \
                mock.patch.object(window, 'click_screen') as click:
            self.assertTrue(window.click_text('OK', index=2, waitTime=0.1))

        positions.assert_called_once_with(
            'OK',
            exact=False,
            regex=False,
            ignoreCase=False,
            minScore=0.0,
            offscreen=True,
            fallbackToScreen=True,
            fullContent=True,
            ocr=None,
            ocrArgs=None,
            predictArgs=None,
        )
        click.assert_called_once_with(250, 270, waitTime=0.1, activate=True)

    def test_click_text_returns_false_for_missing_or_out_of_range_match(self):
        window = NonUIAWindow(101)

        with mock.patch.object(window, 'ocr_text_positions', return_value=[]), \
                mock.patch.object(window, 'click_screen') as click:
            self.assertFalse(window.click_text('OK'))

        click.assert_not_called()

    def test_to_uia_control_is_explicit_and_returns_none_when_provider_fails(self):
        window = NonUIAWindow(101)
        control = object()

        with mock.patch('uiautomation.non_uia_window.auto.ControlFromHandle',
                        return_value=control) as convert:
            self.assertIs(window.to_uia_control(), control)
            self.assertIs(window.to_uia_control(), control)

        self.assertIs(window.window, control)
        convert.assert_called_once_with(101)
        with mock.patch('uiautomation.non_uia_window.auto.ControlFromHandle',
                        side_effect=RuntimeError('provider unavailable')):
            failedWindow = NonUIAWindow(102)
            self.assertIsNone(failedWindow.to_uia_control())
            self.assertIsNone(failedWindow.window)

    def test_update_rect_refreshes_cached_window_bounds(self):
        window = NonUIAWindow(101)
        rect = FakeRect(100, 200, 500, 600)

        with mock.patch('uiautomation.non_uia_window.auto.GetWindowRect', return_value=rect):
            self.assertIs(window._update_rect(), rect)

        self.assertIs(window.rect, rect)
        self.assertEqual((window.left, window.top, window.right, window.bottom), (100, 200, 500, 600))
        self.assertEqual((window.width, window.height), (400, 400))


if __name__ == '__main__':
    unittest.main()
