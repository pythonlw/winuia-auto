import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import winuia as auto
import winuia.browser as browser_module
from winuia.browser import Browser
from winuia.winuia import ControlType


class FakeAddressBar:
    def __init__(self, window):
        self.window = window
        self.keys = []
        self.typed_text = ''
        self.focused = False

    def Exists(self, *args):
        return True

    def SetFocus(self):
        self.focused = True
        return True

    def Press_Hotkey(self, *keys):
        self.keys.append(keys)
        if keys == ('enter',):
            self.window.current_url = self.typed_text
            self.window.Name = 'Loaded {}'.format(self.typed_text)

    def SendKeys(self, text, **kwargs):
        self.typed_text = text


class MissingAddressBar:
    def Exists(self, *args):
        return False


class FakeConsolePrompt:
    def __init__(self):
        self.exists = False
        self.focused = False

    def Exists(self, *args):
        return self.exists

    def SetFocus(self):
        self.focused = True
        return True


class FakeDocument:
    def __init__(self, exists=True, is_offscreen=False, text=None):
        self.exists = exists
        self.IsOffscreen = is_offscreen
        self.ControlType = ControlType.DocumentControl
        self.text = text
        self.links = []
        self.text_controls = []

    def Exists(self, *args):
        return self.exists

    def GetTextPattern(self):
        if self.text is None:
            return None
        return FakeTextPattern(self.text)

    def FindAll(self, controlType, maxDepth):
        if controlType == ControlType.HyperlinkControl:
            return self.links
        if controlType == ControlType.TextControl:
            return self.text_controls
        return []


class FakeTextPattern:
    def __init__(self, text):
        self.DocumentRange = FakeTextRange(text)


class FakeTextRange:
    def __init__(self, text):
        self.text = text

    def GetText(self, max_length):
        return self.text


class FakeContentControl:
    def __init__(self, name, is_offscreen=False, parent=None):
        self.Name = name
        self.IsOffscreen = is_offscreen
        self.parent = parent

    def GetParentControl(self):
        return self.parent


class FakeContainer:
    def __init__(self, control_type=ControlType.PaneControl, parent=None):
        self.ControlType = control_type
        self.parent = parent

    def GetParentControl(self):
        return self.parent


class FakeTab:
    def __init__(self, name):
        self.Name = name


class FakeWindow:
    def __init__(self, class_name='Chrome_WidgetWin_1'):
        self.ClassName = class_name
        self.Name = 'Old page'
        self.current_url = 'https://old.example'
        self.address_names = []
        self.address_regex_names = []
        self.console_search_depths = []
        self.address_bar = FakeAddressBar(self)
        self.console_prompt = FakeConsolePrompt()
        self.document = FakeDocument()
        self.document_controls = [self.document]
        self.window_links = []
        self.window_text_controls = []
        self.tabs = [
            FakeTab('Old page'),
            FakeTab('Example Domain'),
            FakeTab('Example Domain'),
            FakeTab('Example Domain'),
            FakeTab('Another page'),
        ]
        self.tab_urls = [
            {'index': 0, 'name': 'Old page', 'url': self.current_url, 'selected': True},
            {'index': 1, 'name': 'Example Domain', 'url': 'https://example.com/one', 'selected': False},
            {'index': 2, 'name': 'Example Domain', 'url': 'https://example.com/two', 'selected': False},
            {'index': 3, 'name': 'Example Domain', 'url': 'https://example.com/two', 'selected': False},
            {'index': 4, 'name': 'Another page', 'url': 'https://example.com/two', 'selected': False},
        ]
        self.current_tab = self.tabs[0]
        self.selected_by_name = []
        self.selected_by_index = []
        self.selected_by_url = []
        self.browser_hotkeys = []

    def EditControl(self, searchDepth=0xFFFFFFFF, Name=None, RegexName=None):
        if Name is not None:
            self.address_names.append((searchDepth, Name))
        if Name == 'Address and search bar':
            return self.address_bar
        if RegexName == 'Console prompt':
            self.console_search_depths.append(searchDepth)
            return self.console_prompt
        if RegexName is not None:
            self.address_regex_names.append((searchDepth, RegexName))
            if self.ClassName == 'MozillaWindowClass':
                return self.address_bar
        return MissingAddressBar()

    def DocumentControl(self, searchDepth):
        return self.document

    def GetCurrentUrl(self, name, maxDepth, useRegex):
        if useRegex:
            return self.current_url
        if name == 'Address and search bar':
            return self.current_url
        return None

    def FindAll(self, controlType, maxDepth):
        if controlType == ControlType.TabItemControl:
            return self.tabs
        if controlType == ControlType.DocumentControl:
            return self.document_controls
        if controlType == ControlType.HyperlinkControl:
            return self.window_links
        if controlType == ControlType.TextControl:
            return self.window_text_controls
        return []

    def GetCurrentTab(self, maxDepth):
        return self.current_tab

    def SwitchToTabByName(self, name, maxDepth, exact, click, waitTime):
        self.selected_by_name.append((name, maxDepth, exact, click, waitTime))
        return True

    def _SelectTabItem(self, tab, waitTime):
        self.selected_by_index.append(self.tabs.index(tab))
        return True

    def SwitchToTabByUrl(self, url, tabMaxDepth, urlMaxDepth, name,
                         exact, useRegex, switchInterval, restoreOnFail):
        self.selected_by_url.append(
            (url, tabMaxDepth, urlMaxDepth, name, exact, useRegex, switchInterval, restoreOnFail)
        )
        return True

    def GetAllTabUrls(self, name, tabMaxDepth, urlMaxDepth,
                      useRegex, switchInterval, restore):
        self.tab_urls[0]['url'] = self.current_url
        return self.tab_urls

    def Press_Hotkey(self, *keys):
        self.browser_hotkeys.append(keys)


class BrowserApiTest(unittest.TestCase):
    def test_browser_rejects_non_chromium_window_by_default(self):
        with self.assertRaises(ValueError):
            Browser(FakeWindow(class_name='Notepad'))

    def test_get_current_url_tries_localized_address_bar_candidates(self):
        window = FakeWindow()
        browser = Browser(window)

        self.assertEqual(browser.get_current_url(), 'https://old.example')
        self.assertIn((10, 'Address and search bar'), window.address_names)

    def test_navigate_types_url_and_waits_until_state_is_stable(self):
        window = FakeWindow()
        browser = Browser(window)

        result = browser.navigate(
            'https://example.com',
            timeout=0.1,
            interval=0,
            stable_samples=2,
        )

        self.assertTrue(result)
        self.assertTrue(window.address_bar.focused)
        self.assertEqual(window.address_bar.keys, [('ctrl', 'a'), ('enter',)])
        self.assertEqual(window.current_url, 'https://example.com')

    def test_wait_for_page_load_does_not_succeed_without_a_change_signal(self):
        browser = Browser(FakeWindow())

        self.assertFalse(browser.wait_for_page_load(timeout=0, interval=0, stable_samples=1))

    def test_tab_helpers_delegate_to_existing_window_helpers(self):
        window = FakeWindow()
        browser = Browser(window)

        self.assertEqual(browser.get_tabs(), window.tabs)
        self.assertIs(browser.get_current_tab(), window.current_tab)
        self.assertTrue(browser.select_tab('Example', exact=True))
        self.assertTrue(browser.select_tab_by_url('example.com'))
        self.assertEqual(browser.get_all_tab_urls()[0]['url'], window.current_url)
        self.assertEqual(window.selected_by_name[0][0], 'Example')
        self.assertEqual(window.selected_by_url[0][0], 'example.com')

    def test_top_level_package_exports_browser_api(self):
        self.assertIs(auto.Browser, Browser)
        self.assertEqual(auto.CHROMIUM_PROFILE, auto.BrowserProfile(
            name='chromium',
            window_class_names=('Chrome_WidgetWin_1',),
            address_bar_names=(
                'Address and search bar',
                'Search or enter web address',
                '地址和搜索栏',
                '地址栏和搜索栏',
            ),
            console_hotkey=('ctrl', 'shift', 'j'),
        ))

    def test_browser_api_is_released_as_version_0_2_0(self):
        self.assertEqual(auto.VERSION, '0.2.0')

    def test_chrome_and_edge_factories_request_the_expected_executable(self):
        window = FakeWindow()
        with mock.patch.object(browser_module, '_find_browser_window', return_value=window, create=True) as finder:
            chrome = browser_module.Chrome(title='Example')
            edge = browser_module.Edge(title='Example')

        self.assertIs(chrome.window, window)
        self.assertIs(edge.window, window)
        self.assertEqual(finder.call_args_list[0].args[0], 'chrome.exe')
        self.assertEqual(finder.call_args_list[1].args[0], 'msedge.exe')
        self.assertEqual(finder.call_args_list[0].args[1], 'Example')

    def test_document_lookup_prefers_visible_document_control(self):
        window = FakeWindow()
        hidden = FakeDocument(is_offscreen=True)
        visible = FakeDocument()
        window.document = hidden
        window.document_controls = [hidden, visible]

        self.assertIs(Browser(window).get_current_document(), visible)

    def test_browser_navigation_actions_use_cross_language_hotkeys(self):
        window = FakeWindow()
        browser = Browser(window)

        self.assertTrue(browser.back(wait=False))
        self.assertTrue(browser.forward(wait=False))
        self.assertTrue(browser.reload(wait=False))
        self.assertEqual(
            window.browser_hotkeys,
            [('alt', 'left'), ('alt', 'right'), ('ctrl', 'r')],
        )

    def test_new_tab_issues_ctrl_t(self):
        window = FakeWindow()

        self.assertTrue(Browser(window).new_tab(wait_time=0))
        self.assertEqual(window.browser_hotkeys, [('ctrl', 't')])

    def test_new_tab_can_navigate_the_newly_active_tab(self):
        window = FakeWindow()
        browser = Browser(window)

        self.assertTrue(
            browser.new_tab(
                'https://example.com',
                wait_time=0,
                timeout=0.1,
                interval=0,
                stable_samples=2,
            )
        )
        self.assertEqual(window.browser_hotkeys, [('ctrl', 't')])
        self.assertEqual(window.current_url, 'https://example.com')

    def test_close_tab_closes_all_tabs_matching_title(self):
        window = FakeWindow()

        self.assertTrue(Browser(window).close_tab('Example Domain', exact=True, wait_time=0))
        self.assertEqual(window.selected_by_index, [3, 2, 1])
        self.assertEqual(
            window.browser_hotkeys,
            [('ctrl', 'w'), ('ctrl', 'w'), ('ctrl', 'w')],
        )

    def test_close_tab_uses_title_and_url_to_select_duplicate_tabs(self):
        window = FakeWindow()

        self.assertTrue(
            Browser(window).close_tab(
                'Example Domain',
                url='https://example.com/two',
                exact=True,
                wait_time=0,
            )
        )
        self.assertEqual(window.selected_by_index, [3, 2])
        self.assertEqual(window.browser_hotkeys, [('ctrl', 'w'), ('ctrl', 'w')])

    def test_close_tab_index_takes_priority_over_url(self):
        window = FakeWindow()

        self.assertTrue(
            Browser(window).close_tab(
                2,
                url='https://ignored.example',
                exact=True,
                wait_time=0,
            )
        )
        self.assertEqual(window.selected_by_index, [2])
        self.assertEqual(window.browser_hotkeys, [('ctrl', 'w')])

    def test_close_tab_empty_title_filters_by_url(self):
        window = FakeWindow()

        self.assertTrue(
            Browser(window).close_tab(
                '',
                url='https://example.com/two',
                exact=True,
                wait_time=0,
            )
        )
        self.assertEqual(window.selected_by_index, [4, 3, 2])
        self.assertEqual(
            window.browser_hotkeys,
            [('ctrl', 'w'), ('ctrl', 'w'), ('ctrl', 'w')],
        )

    def test_close_tab_empty_title_and_url_raises_a_clear_error(self):
        with self.assertRaisesRegex(ValueError, 'at least one'):
            Browser(FakeWindow()).close_tab('', url='', wait_time=0)

    def test_forward_returns_false_after_a_bounded_no_change_wait(self):
        browser = Browser(FakeWindow())

        self.assertFalse(
            browser.forward(
                timeout=1,
                interval=0,
                stable_samples=1,
                no_change_timeout=0,
            )
        )

    def test_reload_can_wait_for_a_stable_same_page_state(self):
        browser = Browser(FakeWindow())

        self.assertTrue(
            browser.reload(
                timeout=1,
                interval=0,
                stable_samples=1,
            )
        )

    def test_top_level_package_exports_browser_factories(self):
        self.assertIs(auto.Chrome, browser_module.Chrome)
        self.assertIs(auto.Edge, browser_module.Edge)

    def test_firefox_profile_uses_regex_address_bar_locator(self):
        window = FakeWindow(class_name='MozillaWindowClass')
        browser = Browser(window, profile=browser_module.FIREFOX_PROFILE)

        self.assertEqual(browser.get_current_url(), 'https://old.example')
        self.assertTrue(window.address_regex_names)

    def test_get_all_links_uses_current_document_and_filters_offscreen_controls(self):
        window = FakeWindow()
        visible_link = FakeContentControl('Visible link')
        hidden_link = FakeContentControl('Hidden link', is_offscreen=True)
        window.document.links = [visible_link, hidden_link]

        self.assertEqual(Browser(window).get_all_links(), [visible_link])

    def test_get_all_text_prefers_document_text_pattern(self):
        window = FakeWindow()
        window.document.text = 'First\nSecond'

        self.assertEqual(Browser(window).get_all_text(), 'First\nSecond')

    def test_get_all_text_falls_back_to_visible_text_control_names(self):
        window = FakeWindow()
        window.document.text_controls = [
            FakeContentControl('First'),
            FakeContentControl('Hidden', is_offscreen=True),
            FakeContentControl('Second'),
            FakeContentControl('First'),
        ]

        self.assertEqual(Browser(window).get_all_text(), 'First\nSecond')

    def test_get_all_links_falls_back_to_window_controls_with_document_ancestors(self):
        window = FakeWindow()
        page_link = FakeContentControl('Page link', parent=window.document)
        browser_link = FakeContentControl('Browser link', parent=FakeContainer())
        window.window_links = [page_link, browser_link]

        self.assertEqual(Browser(window).get_all_links(), [page_link])

    def test_get_all_text_falls_back_to_window_controls_with_document_ancestors(self):
        window = FakeWindow()
        page_text = FakeContentControl('Page text', parent=window.document)
        browser_text = FakeContentControl('Browser text', parent=FakeContainer())
        window.window_text_controls = [page_text, browser_text]

        self.assertEqual(Browser(window).get_all_text(), 'Page text')

    def test_execute_javascript_types_a_javascript_url_without_waiting_for_navigation(self):
        window = FakeWindow()
        browser = Browser(window)

        self.assertTrue(browser.execute_javascript('document.title = "Ready"'))
        self.assertTrue(window.address_bar.focused)
        self.assertEqual(window.address_bar.typed_text, 'javascript:document.title = "Ready"')
        self.assertEqual(window.address_bar.keys, [('ctrl', 'a'), ('enter',)])

    def test_execute_javascript_console_can_unlock_pasting_and_closes_tools(self):
        window = FakeWindow()
        browser = Browser(window)
        with mock.patch.object(browser_module, 'GetClipboardText', return_value='before') as get_clipboard, \
                mock.patch.object(browser_module, 'SetClipboardText', return_value=True) as set_clipboard, \
                mock.patch.object(browser_module, 'SendKeys') as send_keys, \
                mock.patch.object(browser, '_focus_devtools_console') as focus_console, \
                mock.patch.object(browser_module.time, 'sleep') as sleep:
            self.assertTrue(
                browser.execute_javascript(
                    'document.title = "Ready"',
                    method='console',
                    allow_pasting=True,
                    paste=True,
                )
            )

        focus_console.assert_called_once_with()
        get_clipboard.assert_called_once_with()
        self.assertEqual(
            set_clipboard.call_args_list,
            [
                mock.call('document.title = "Ready"'),
                mock.call('before'),
            ],
        )
        self.assertEqual(
            send_keys.call_args_list,
            [
                mock.call('allow pasting{Enter}', interval=0.01, waitTime=0),
                mock.call('{Ctrl}v{Enter}', waitTime=0),
                mock.call('{F12}', waitTime=0),
            ],
        )
        sleep.assert_called_once_with(0.5)
        self.assertEqual(window.browser_hotkeys, [('ctrl', 'shift', 'j')])

    def test_execute_javascript_console_types_script_by_default(self):
        window = FakeWindow()
        browser = Browser(window)
        with mock.patch.object(browser, '_focus_devtools_console') as focus_console, \
                mock.patch.object(browser_module, 'SendKeys') as send_keys, \
                mock.patch.object(browser_module.time, 'sleep') as sleep:
            self.assertTrue(
                browser.execute_javascript(
                    'document.title = "Ready"',
                    method='console',
                )
            )

        focus_console.assert_called_once_with()
        self.assertEqual(
            send_keys.call_args_list,
            [
                mock.call('document.title = "Ready"{Enter}', interval=0.01, waitTime=0),
                mock.call('{F12}', waitTime=0),
            ],
        )
        sleep.assert_called_once_with(0.5)

    def test_execute_javascript_console_can_leave_tools_open(self):
        window = FakeWindow()
        browser = Browser(window)
        with mock.patch.object(browser_module, 'GetClipboardText', return_value='before'), \
                mock.patch.object(browser_module, 'SetClipboardText', return_value=True), \
                mock.patch.object(browser_module, 'SendKeys') as send_keys, \
                mock.patch.object(browser, '_focus_devtools_console'), \
                mock.patch.object(browser_module.time, 'sleep'):
            self.assertTrue(
                browser.execute_javascript(
                    'document.title = "Ready"',
                    method='console',
                    close_console=False,
                    paste=True,
                )
            )

        self.assertNotIn(mock.call('{F12}', waitTime=0), send_keys.call_args_list)

    def test_execute_javascript_console_leaves_a_preopened_console_unchanged(self):
        window = FakeWindow()
        window.console_prompt.exists = True
        browser = Browser(window)
        with mock.patch.object(browser, '_focus_devtools_console') as focus_console, \
                mock.patch.object(browser_module, 'SendKeys') as send_keys, \
                mock.patch.object(browser_module.time, 'sleep') as sleep:
            self.assertTrue(
                browser.execute_javascript(
                    'console.log("hello")',
                    method='console',
                )
            )

        focus_console.assert_called_once_with()
        self.assertEqual(window.browser_hotkeys, [])
        self.assertEqual(
            send_keys.call_args_list,
            [mock.call('console.log("hello"){Enter}', interval=0.01, waitTime=0)],
        )
        sleep.assert_not_called()

    def test_focus_devtools_console_sets_focus_to_console_prompt(self):
        window = FakeWindow()
        window.console_prompt.exists = True
        browser = Browser(window)

        browser._focus_devtools_console()

        self.assertTrue(window.console_prompt.focused)
        self.assertGreater(
            window.console_search_depths[-1],
            browser.document_max_depth + 4,
        )

    def test_top_level_package_exports_firefox_profile(self):
        self.assertIs(auto.FIREFOX_PROFILE, browser_module.FIREFOX_PROFILE)


    def test_wait_page_load_aliases_wait_for_page_load(self):
        browser = Browser(FakeWindow())

        with mock.patch.object(browser, 'wait_for_page_load', return_value=True) as wait:
            self.assertTrue(browser.WaitPageLoad(timeout=2))

        wait.assert_called_once_with(timeout=2)


if __name__ == '__main__':
    unittest.main()
