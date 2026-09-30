from __future__ import absolute_import

from dataclasses import dataclass
import time
from typing import Any, List, Optional, Tuple, Union

from .winuia import (
    _AutomationClient,
    ControlType,
    GetClipboardText,
    GetProcesses,
    SendKeys,
    SetClipboardText,
    WindowControl,
)
from .events import EventHub


@dataclass(frozen=True)
class BrowserProfile:
    """UI Automation selectors for one browser family."""

    name: str
    window_class_names: Tuple[str, ...]
    address_bar_names: Tuple[str, ...]
    address_bar_regex_names: Tuple[str, ...] = ()
    console_hotkey: Tuple[str, ...] = ()


CHROMIUM_PROFILE = BrowserProfile(
    name='chromium',
    window_class_names=('Chrome_WidgetWin_1',),
    address_bar_names=(
        'Address and search bar',
        'Search or enter web address',
        '地址和搜索栏',
        '地址栏和搜索栏',
    ),
    console_hotkey=('ctrl', 'shift', 'j'),
)

FIREFOX_PROFILE = BrowserProfile(
    name='firefox',
    window_class_names=('MozillaWindowClass',),
    address_bar_names=(
        'Search or enter address',
        'Search with Google or enter address',
        '搜索或输入网址',
        '使用 Google 搜索或输入网址',
    ),
    address_bar_regex_names=(
        r'^Search with .+ or enter address$',
        r'^使用 .+ 搜索或输入网址$',
    ),
    console_hotkey=('ctrl', 'shift', 'k'),
)


def _find_browser_window(executable_name: str, title: Optional[str] = None,
                         timeout: float = 10.0, search_interval: float = 0.2):
    """Find a Chromium top-level window owned by the requested executable."""
    normalized_name = executable_name.lower()
    process_ids = {
        process.pid
        for process in GetProcesses(detailedInfo=False)
        if process.exeName.lower() == normalized_name
    }
    if not process_ids:
        raise LookupError('{} is not running.'.format(executable_name))

    normalized_title = title.lower() if title else None

    def compare(control, depth):
        try:
            if control.ProcessId not in process_ids:
                return False
            if normalized_title is None:
                return True
            return normalized_title in (control.Name or '').lower()
        except Exception:
            return False

    window = WindowControl(
        searchDepth=1,
        searchInterval=search_interval,
        ClassName=CHROMIUM_PROFILE.window_class_names[0],
        Compare=compare,
    )
    if not window.Exists(timeout, search_interval, False):
        detail = ' with title containing {!r}'.format(title) if title else ''
        raise LookupError(
            'Could not find a {} browser window{}.'.format(executable_name, detail)
        )
    return window


def _create_browser(executable_name: str, title: Optional[str] = None,
                    timeout: float = 10.0, search_interval: float = 0.2,
                    **browser_kwargs):
    window = _find_browser_window(executable_name, title, timeout, search_interval)
    return Browser(window, **browser_kwargs)


def Chrome(title: Optional[str] = None, timeout: float = 10.0,
           search_interval: float = 0.2, **browser_kwargs):
    """Find a Chrome window and return its Browser facade."""
    return _create_browser('chrome.exe', title, timeout, search_interval, **browser_kwargs)


def Edge(title: Optional[str] = None, timeout: float = 10.0,
         search_interval: float = 0.2, **browser_kwargs):
    """Find an Edge window and return its Browser facade."""
    return _create_browser('msedge.exe', title, timeout, search_interval, **browser_kwargs)


@dataclass(frozen=True)
class BrowserPageState:
    """A small, UIA-derived snapshot used to detect navigation completion."""

    url: Optional[str]
    title: str
    document_exists: bool


class Browser:
    """
    High-level UI Automation helpers for a caller-provided Chromium window.

    The class delegates URL and tab operations to the existing Control helpers
    and adds browser-specific address-bar navigation and page-load waiting.
    """

    def __init__(self, window: Any, profile: BrowserProfile = CHROMIUM_PROFILE,
                 address_bar_max_depth: int = 10, tab_max_depth: int = 10,
                 document_max_depth: int = 12):
        if window is None:
            raise ValueError('window must be a browser UI Automation control.')
        if not isinstance(profile, BrowserProfile):
            raise TypeError('profile must be a BrowserProfile.')
        class_name = getattr(window, 'ClassName', '')
        if profile.window_class_names and class_name not in profile.window_class_names:
            raise ValueError(
                'window class {!r} does not match the {} browser profile.'.format(class_name, profile.name)
            )

        self.window = window
        self.profile = profile
        self.address_bar_max_depth = address_bar_max_depth
        self.tab_max_depth = tab_max_depth
        self.document_max_depth = document_max_depth
        self._address_bar_name = None
        self._address_bar_regex_name = None
        self.last_page_state = None
        self._event_hub = None

    def __getattr__(self, name: str):
        """Delegate unknown attributes/methods to the underlying window control.

        让 browser.SetTopmost / Minimize / Maximize / Restore / SetActive /
        Show / Hide / MoveWindow / Close / Click 等直接可用。
        """
        try:
            window = object.__getattribute__(self, 'window')
        except AttributeError:
            raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")
        return getattr(window, name)

    def SetTopmost(self, isTopmost: bool = True, *args, **kwargs):
        return self.window.SetTopmost(isTopmost, *args, **kwargs)

    def Minimize(self, *args, **kwargs):
        return self.window.Minimize(*args, **kwargs)

    def Maximize(self, *args, **kwargs):
        return self.window.Maximize(*args, **kwargs)

    def Restore(self, *args, **kwargs):
        return self.window.Restore(*args, **kwargs)

    def SetActive(self, *args, **kwargs):
        return self.window.SetActive(*args, **kwargs)

    def Show(self, *args, **kwargs):
        return self.window.Show(*args, **kwargs)

    def Hide(self, *args, **kwargs):
        return self.window.Hide(*args, **kwargs)

    def Close(self, *args, **kwargs):
        return self.window.Close(*args, **kwargs)

    def Click(self, *args, **kwargs):
        return self.window.Click(*args, **kwargs)

    def MoveToCenter(self, *args, **kwargs):
        return self.window.MoveToCenter(*args, **kwargs)

    def MoveWindow(self, *args, **kwargs):
        return self.window.MoveWindow(*args, **kwargs)

    def SetFocus(self, *args, **kwargs):
        return self.window.SetFocus(*args, **kwargs)

    def WheelUp(self, *args, **kwargs):
        return self.window.WheelUp(*args, **kwargs)
    
    def WheelDown(self, *args, **kwargs):
        return self.window.WheelDown(*args, **kwargs)

    def _address_bar_candidates(self) -> Tuple[str, ...]:
        if self._address_bar_name:
            return (self._address_bar_name,) + tuple(
                name for name in self.profile.address_bar_names if name != self._address_bar_name
            )
        return self.profile.address_bar_names

    def _address_bar_regex_candidates(self) -> Tuple[str, ...]:
        if self._address_bar_regex_name:
            return (self._address_bar_regex_name,) + tuple(
                name for name in self.profile.address_bar_regex_names
                if name != self._address_bar_regex_name
            )
        return self.profile.address_bar_regex_names

    def get_address_bar(self):
        """Return the current address-bar EditControl or raise LookupError."""
        if self._address_bar_regex_name:
            address_bar = self.window.EditControl(
                searchDepth=self.address_bar_max_depth,
                RegexName=self._address_bar_regex_name,
            )
            if address_bar.Exists(0, 0):
                return address_bar

        for name in self._address_bar_candidates():
            address_bar = self.window.EditControl(
                searchDepth=self.address_bar_max_depth,
                Name=name,
            )
            if address_bar.Exists(0, 0):
                self._address_bar_name = name
                self._address_bar_regex_name = None
                return address_bar

        for name in self._address_bar_regex_candidates():
            address_bar = self.window.EditControl(
                searchDepth=self.address_bar_max_depth,
                RegexName=name,
            )
            if address_bar.Exists(0, 0):
                self._address_bar_name = None
                self._address_bar_regex_name = name
                return address_bar

        raise LookupError(
            'Could not find a browser address bar for the {} profile.'.format(self.profile.name)
        )

    def get_current_url(self) -> Optional[str]:
        """Return the active tab URL using the existing window URL helper."""
        self.get_address_bar()
        if self._address_bar_regex_name:
            return self.window.GetCurrentUrl(
                self._address_bar_regex_name,
                self.address_bar_max_depth,
                True,
            )
        return self.window.GetCurrentUrl(
            self._address_bar_name,
            self.address_bar_max_depth,
            False,
        )

    def get_tabs(self) -> List[Any]:
        """Return all tab items using the existing recursive tab lookup."""
        return self.window.FindAll(ControlType.TabItemControl, maxDepth=self.tab_max_depth)

    def get_current_tab(self):
        """Return the selected tab using the existing window helper."""
        return self.window.GetCurrentTab(self.tab_max_depth)

    def select_tab(self, tab: Union[str, int], exact: bool = False,
                   wait_time: float = 0.3) -> bool:
        """Select a tab by title or zero-based index."""
        if isinstance(tab, int):
            tabs = self.get_tabs()
            if tab < 0 or tab >= len(tabs):
                return False
            return self.window._SelectTabItem(tabs[tab], waitTime=wait_time)
        if not isinstance(tab, str):
            raise TypeError('tab must be a title string or zero-based index.')
        return self.window.SwitchToTabByName(
            tab,
            self.tab_max_depth,
            exact,
            True,
            wait_time,
        )

    def select_tab_by_url(self, url: str, exact: bool = False,
                          switch_interval: float = 0.3,
                          restore_on_fail: bool = True) -> bool:
        """Select a tab by URL using the existing window URL helper."""
        if not isinstance(url, str) or not url:
            raise ValueError('url must be a non-empty string.')
        self.get_address_bar()
        address_bar_name = self._address_bar_regex_name or self._address_bar_name
        use_regex = bool(self._address_bar_regex_name)
        return self.window.SwitchToTabByUrl(
            url,
            self.tab_max_depth,
            self.address_bar_max_depth,
            address_bar_name,
            exact,
            use_regex,
            switch_interval,
            restore_on_fail,
        )

    def get_all_tab_urls(self, switch_interval: float = 0.3,
                         restore: bool = True):
        """Return all tab URLs using the existing window URL helper."""
        self.get_address_bar()
        address_bar_name = self._address_bar_regex_name or self._address_bar_name
        use_regex = bool(self._address_bar_regex_name)
        return self.window.GetAllTabUrls(
            address_bar_name,
            self.tab_max_depth,
            self.address_bar_max_depth,
            use_regex,
            switch_interval,
            restore,
        )

    def new_tab(self, url: Optional[str] = None, wait: bool = True,
                timeout: float = 30.0, interval: float = 0.2,
                stable_samples: int = 3, input_interval: float = 0.01,
                wait_time: float = 0.3) -> bool:
        """Open a new browser tab and optionally navigate it to a URL."""
        if url is not None and (not isinstance(url, str) or not url):
            raise ValueError('url must be a non-empty string when provided.')
        self.window.Press_Hotkey('ctrl', 't')
        time.sleep(wait_time)
        if url is not None:
            return self.navigate(
                url,
                wait=wait,
                timeout=timeout,
                interval=interval,
                stable_samples=stable_samples,
                input_interval=input_interval,
            )
        return True

    def close_tab(self, tab: Optional[Union[str, int]] = None,
                  url: Optional[str] = None, exact: bool = False,
                  wait_time: float = 0.3) -> bool:
        """Close one indexed tab, or every tab matching title and URL filters."""
        if isinstance(tab, int):
            if not self.select_tab(tab, exact=exact, wait_time=wait_time):
                return False
            return self._close_current_tab(wait_time)
        elif tab is not None and not isinstance(tab, str):
            raise TypeError('tab must be a title string or zero-based index.')

        if url is not None and not isinstance(url, str):
            raise TypeError('url must be a string when provided.')
        if tab is None and url is None:
            return self._close_current_tab(wait_time)

        title_filter = tab or None
        url_filter = url or None
        if title_filter is None and url_filter is None:
            raise ValueError('at least one non-empty tab title or url is required.')

        indexes = self._matching_tab_indexes(title_filter, url_filter, exact)
        if not indexes:
            return False
        for index in indexes:
            if not self.select_tab(index, wait_time=wait_time):
                return False
            self._close_current_tab(wait_time)
        return True

    def _close_current_tab(self, wait_time: float) -> bool:
        self.window.Press_Hotkey('ctrl', 'w')
        time.sleep(wait_time)
        return True

    @staticmethod
    def _tab_metadata_matches(value: Optional[str], expected: Optional[str],
                              exact: bool) -> bool:
        if expected is None:
            return True
        value = value or ''
        return value == expected if exact else expected.lower() in value.lower()

    def _matching_tab_indexes(self, title: Optional[str], url: Optional[str],
                              exact: bool) -> List[int]:
        indexes = []
        for item in self.get_all_tab_urls():
            if not self._tab_metadata_matches(item.get('name'), title, exact):
                continue
            if not self._tab_metadata_matches(item.get('url'), url, exact):
                continue
            indexes.append(item['index'])
        return sorted(indexes, reverse=True)

    def get_current_document(self):
        """Return the visible DocumentControl exposed by renderer accessibility."""
        visible_document = None
        fallback_document = None
        for document in self.window.FindAll(
                ControlType.DocumentControl,
                maxDepth=self.document_max_depth):
            try:
                if not document.Exists(0, 0):
                    continue
                if fallback_document is None:
                    fallback_document = document
                if not getattr(document, 'IsOffscreen', False):
                    visible_document = document
                    break
            except Exception:
                continue
        if visible_document is not None:
            return visible_document
        if fallback_document is not None:
            return fallback_document

        document = self.window.DocumentControl(searchDepth=self.document_max_depth)
        if document.Exists(0, 0):
            return document
        return None

    @staticmethod
    def _is_visible_control(control: Any) -> bool:
        try:
            return not control.IsOffscreen
        except Exception:
            return True

    @staticmethod
    def _has_document_ancestor(control: Any, max_depth: int = 32) -> bool:
        current = control
        for _ in range(max_depth):
            try:
                current = current.GetParentControl()
            except Exception:
                return False
            if current is None:
                return False
            try:
                if current.ControlType == ControlType.DocumentControl:
                    return True
            except Exception:
                continue
        return False

    def _find_document_controls(self, control_type: int, max_depth: Optional[int] = None,
                                visible_only: bool = True) -> List[Any]:
        document = self.get_current_document()
        root = document or self.window
        search_depth = self.document_max_depth if max_depth is None else max_depth
        controls = root.FindAll(
            control_type,
            maxDepth=search_depth,
        )
        if visible_only:
            controls = [control for control in controls if self._is_visible_control(control)]
        if controls or document is None:
            return controls

        # Chromium can expose page descendants only from the window tree even
        # though those controls still retain a DocumentControl ancestor.
        controls = [
            control
            for control in self.window.FindAll(control_type, maxDepth=search_depth + 4)
            if self._has_document_ancestor(control)
        ]
        if not visible_only:
            return controls
        return [control for control in controls if self._is_visible_control(control)]

    def get_all_links(self, max_depth: Optional[int] = None,
                      visible_only: bool = True) -> List[Any]:
        """Return hyperlink controls exposed below the current document."""
        return self._find_document_controls(
            ControlType.HyperlinkControl,
            max_depth=max_depth,
            visible_only=visible_only,
        )

    def get_all_text(self, max_depth: Optional[int] = None,
                     visible_only: bool = True) -> str:
        """
        Return text exposed by the current document.

        TextPattern is preferred because it preserves the document's text
        sequence. The fallback joins visible TextControl names.
        """
        document = self.get_current_document()
        if document is not None:
            try:
                text_pattern = document.GetTextPattern()
                if text_pattern:
                    text = text_pattern.DocumentRange.GetText(-1)
                    if text is not None:
                        return text
            except Exception:
                pass

        texts = []
        seen = set()
        for control in self._find_document_controls(
                ControlType.TextControl,
                max_depth=max_depth,
                visible_only=visible_only):
            try:
                text = control.Name
            except Exception:
                continue
            if text and text not in seen:
                seen.add(text)
                texts.append(text)
        return '\n'.join(texts)

    def _capture_page_state(self) -> BrowserPageState:
        try:
            url = self.get_current_url()
        except (LookupError, AttributeError):
            url = None
        try:
            title = self.window.Name
        except Exception:
            title = ''
        try:
            document_exists = self.get_current_document() is not None
        except (AttributeError, LookupError):
            document_exists = False
        return BrowserPageState(url=url, title=title, document_exists=document_exists)

    def wait_for_page_load(self, timeout: float = 30.0, interval: float = 0.2,
                           stable_samples: int = 3,
                           previous_state: Optional[BrowserPageState] = None,
                           require_change: bool = True,
                           no_change_timeout: Optional[float] = None) -> bool:
        """
        Wait for a navigation change followed by consecutive stable UIA states.

        This deliberately does not treat a missing localized Stop button as
        evidence that a navigation is complete.
        """
        if timeout < 0:
            raise ValueError('timeout must be greater than or equal to zero.')
        if interval < 0:
            raise ValueError('interval must be greater than or equal to zero.')
        if stable_samples < 1:
            raise ValueError('stable_samples must be at least one.')
        if no_change_timeout is not None and no_change_timeout < 0:
            raise ValueError('no_change_timeout must be greater than or equal to zero.')

        baseline = previous_state or self._capture_page_state()
        started_at = time.monotonic()
        deadline = started_at + timeout
        no_change_deadline = (
            started_at + no_change_timeout if no_change_timeout is not None else None
        )
        changed = False
        stable_count = 0
        last_state = None

        while True:
            state = self._capture_page_state()
            self.last_page_state = state
            if state != baseline:
                changed = True

            if changed or not require_change:
                if state == last_state:
                    stable_count += 1
                else:
                    last_state = state
                    stable_count = 1
                if stable_count >= stable_samples:
                    return True

            now = time.monotonic()
            if not changed and no_change_deadline is not None and now >= no_change_deadline:
                return False
            if now >= deadline:
                return False
            time.sleep(interval)

    def navigate(self, url: str, wait: bool = True, timeout: float = 30.0,
                 interval: float = 0.2, stable_samples: int = 3,
                 input_interval: float = 0.01) -> bool:
        """Navigate the active tab through the browser address bar."""
        if not isinstance(url, str) or not url:
            raise ValueError('url must be a non-empty string.')

        previous_state = self._capture_page_state()
        address_bar = self.get_address_bar()
        address_bar.SetFocus()
        address_bar.Press_Hotkey('ctrl', 'a')
        address_bar.SendKeys(url, interval=input_interval)
        address_bar.Press_Hotkey('enter')
        if not wait:
            return True
        return self.wait_for_page_load(
            timeout=timeout,
            interval=interval,
            stable_samples=stable_samples,
            previous_state=previous_state,
        )

    def _execute_address_bar_javascript(self, script: str,
                                        input_interval: float) -> bool:
        """Execute a javascript: URL through the focused browser address bar."""
        javascript_url = script
        if not script.lstrip().lower().startswith('javascript:'):
            javascript_url = 'javascript:' + script

        address_bar = self.get_address_bar()
        address_bar.SetFocus()
        address_bar.Press_Hotkey('ctrl', 'a')
        address_bar.SendKeys(javascript_url, interval=input_interval)
        address_bar.Press_Hotkey('enter')
        return True

    def _focus_devtools_console(self) -> None:
        """Focus the exposed DevTools Console prompt."""
        console = self.window.EditControl(RegexName='Console prompt')
        if not console.Exists(1):
            raise LookupError('Could not find the DevTools Console prompt.')
        if not console.SetFocus():
            raise LookupError('Could not focus the DevTools Console prompt.')

    def _is_devtools_console_open(self) -> bool:
        """Return whether the DevTools Console prompt is currently exposed."""
        console = self.window.EditControl(RegexName='Console prompt')
        return console.Exists(1)

    @staticmethod
    def _escape_send_keys_text(text: str) -> str:
        return ''.join(
            '{{}' if char == '{' else '{}}' if char == '}' else char
            for char in text
        )

    def _execute_console_javascript(self, script: str, input_interval: float,
                                    allow_pasting: bool, close_console: bool,
                                    console_open_wait: float, paste: bool) -> bool:
        """Execute a script in the focused DevTools console."""
        if not self.profile.console_hotkey:
            raise NotImplementedError(
                'The {} browser profile does not define a DevTools console shortcut.'.format(
                    self.profile.name
                )
            )

        console_opened_by_call = not self._is_devtools_console_open()
        if console_opened_by_call:
            self.window.Press_Hotkey(*self.profile.console_hotkey)
        try:
            if console_opened_by_call:
                time.sleep(console_open_wait)
            self._focus_devtools_console()
            if not paste:
                SendKeys(
                    self._escape_send_keys_text(script) + '{Enter}',
                    interval=input_interval,
                    waitTime=0,
                )
                return True

            previous_clipboard = GetClipboardText()
            try:
                if allow_pasting:
                    SendKeys('allow pasting{Enter}', interval=input_interval, waitTime=0)
                if not SetClipboardText(script):
                    return False
                SendKeys('{Ctrl}v{Enter}', waitTime=0)
            finally:
                SetClipboardText(previous_clipboard)
            return True
        finally:
            if close_console and console_opened_by_call:
                SendKeys('{F12}', waitTime=0)

    def execute_javascript(self, script: str, method: str = 'address_bar',
                           input_interval: float = 0.01,
                           allow_pasting: bool = False,
                           close_console: bool = True,
                           console_open_wait: float = 0.5,
                           paste: bool = False) -> bool:
        """
        Execute JavaScript through the browser address bar or DevTools console.

        The default address-bar mode enters a javascript: URL. Console mode
        types the script into DevTools by default and optionally closes DevTools
        after it is sent. Pass paste=True to use the clipboard instead. Neither
        mode retrieves a JavaScript return value.
        method: str = 'address_bar'| "console"
        """
        if not isinstance(script, str) or not script.strip():
            raise ValueError('script must be a non-empty string.')
        if not isinstance(method, str):
            raise TypeError('method must be "address_bar" or "console".')
        if console_open_wait < 0:
            raise ValueError('console_open_wait must be greater than or equal to zero.')

        normalized_method = method.lower()
        if normalized_method == 'address_bar':
            return self._execute_address_bar_javascript(script, input_interval)
        if normalized_method == 'console':
            return self._execute_console_javascript(
                script,
                input_interval,
                allow_pasting,
                close_console,
                console_open_wait,
                paste,
            )
        raise ValueError('method must be "address_bar" or "console".')

    def _run_navigation_hotkey(self, keys: Tuple[str, ...], wait: bool = True,
                               timeout: float = 30.0, interval: float = 0.2,
                               stable_samples: int = 3,
                               require_change: bool = True,
                               no_change_timeout: Optional[float] = None) -> bool:
        previous_state = self._capture_page_state()
        self.window.Press_Hotkey(*keys)
        if not wait:
            return True
        return self.wait_for_page_load(
            timeout=timeout,
            interval=interval,
            stable_samples=stable_samples,
            previous_state=previous_state,
            require_change=require_change,
            no_change_timeout=no_change_timeout,
        )

    def back(self, wait: bool = True, timeout: float = 30.0,
             interval: float = 0.2, stable_samples: int = 3,
             no_change_timeout: Optional[float] = 1.0) -> bool:
        """Navigate backward with the browser-standard Alt+Left shortcut."""
        return self._run_navigation_hotkey(
            ('alt', 'left'), wait, timeout, interval, stable_samples,
            True, no_change_timeout,
        )

    def forward(self, wait: bool = True, timeout: float = 30.0,
                interval: float = 0.2, stable_samples: int = 3,
                no_change_timeout: Optional[float] = 1.0) -> bool:
        """Navigate forward with the browser-standard Alt+Right shortcut."""
        return self._run_navigation_hotkey(
            ('alt', 'right'), wait, timeout, interval, stable_samples,
            True, no_change_timeout,
        )

    def reload(self, wait: bool = True, timeout: float = 30.0,
               interval: float = 0.2, stable_samples: int = 3) -> bool:
        """Reload the active tab and wait for stable UIA state."""
        return self._run_navigation_hotkey(
            ('ctrl', 'r'), wait, timeout, interval, stable_samples,
            False,
        )

    def listen_focus_changed(self, callback: Any, auto_pump: bool = True):
        """Return a context manager for focus changes while using this browser."""
        if self._event_hub is None:
            self._event_hub = EventHub(
                _AutomationClient.instance().IUIAutomation,
                autoPump=auto_pump,
            )
        return self._event_hub.listen_focus_changed(callback)

    def wait_page_load(self, *args, **kwargs) -> bool:
        """AHK-compatible alias that dynamically delegates to wait_for_page_load."""
        return self.wait_for_page_load(*args, **kwargs)

    GetAddressBar = get_address_bar
    GetCurrentUrl = get_current_url
    GetTabs = get_tabs
    GetCurrentTab = get_current_tab
    SelectTab = select_tab
    SelectTabByUrl = select_tab_by_url
    GetAllTabUrls = get_all_tab_urls
    NewTab = new_tab
    CloseTab = close_tab
    GetCurrentDocument = get_current_document
    GetAllLinks = get_all_links
    GetAllText = get_all_text
    WaitForPageLoad = wait_for_page_load
    WaitPageLoad = wait_page_load
    ListenFocusChanged = listen_focus_changed
    Navigate = navigate
    ExecuteJavascript = execute_javascript
    Back = back
    Forward = forward
    Reload = reload
