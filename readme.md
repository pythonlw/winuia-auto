# uiautomation_new - Refactored Python UIAutomation for Windows

`uiautomation_new` is a refactored Windows UI Automation package based on the classic `uiautomation` API. It keeps the familiar import style and most legacy function names while adding a cleaner internal architecture, modern input helpers, safer clicking, tab-window utilities, visual matching helpers, and PyPI-ready packaging metadata.

This package is designed for automating Windows desktop applications that expose Microsoft UIAutomation providers, including Win32, WinForms, WPF, Modern UI, Qt-based apps, browser windows, and Electron-based apps when accessibility support is enabled.

## Installation

```bash
pip install uiautomation-new
```

The default installation includes `comtypes`, `pywin32`, `Pillow`, `numpy`,
`opencv-python`, and `pynput`. Image matching and hotkey helpers work without
installing feature extras. This project does not depend on `pyautogui`.

Development tools remain optional:

```bash
pip install "uiautomation-new[dev]"
```

## Compatibility

The public compatibility layer is intentionally preserved:

```python
import uiautomation as auto

window = auto.GetForegroundControl()
button = window.ButtonControl(Name="OK")
button.Click()
```

Most old names such as `Click`, `SendKeys`, `ControlType`, `PatternId`, `PropertyId`, `WindowControl`, `ButtonControl`, and `EditControl` remain available from the top-level package. New code can also use the added helper APIs described below.

## What Changed in This Refactor

### Modular Architecture

The old project was centered around one very large `uiautomation.py` file. This refactor starts splitting responsibilities into focused modules:

- `uiautomation/enums.py`: UIAutomation and Win32 integer enums such as `ControlType`, `PatternId`, `PropertyId`, `Keys`, `MouseEventFlag`, and `KeyboardEventFlag`.
- `uiautomation/structures.py`: `Rect` and ctypes input structures such as `INPUT`, `MOUSEINPUT`, `KEYBDINPUT`, and `HARDWAREINPUT`.
- `uiautomation/inputs/core.py`: low-level `SendInput`, `MouseInput`, `KeyboardInput`, and virtual-key scan-code helpers.
- `uiautomation/inputs/keyboard.py`: `pynput` hotkey helpers.
- `uiautomation/win32_api.py`: pywin32-first, ctypes-fallback wrappers for selected Win32 APIs.
- `uiautomation/client.py`: thread-safe singleton helpers and package DLL path handling.

The original `uiautomation.py` remains as a compatibility aggregation layer while larger areas such as controls, patterns, bitmap handling, and logging are migrated progressively.

### Modernized Constants and Rect

- Classic constant classes have been moved to `enum.IntEnum` while keeping int-compatible behavior.
- `Rect` is now a dataclass-compatible helper in `structures.py`.
- Empty rectangle detection now treats zero or negative width/height as empty.

### Modern Input Simulation

- Mouse clicks, mouse button down/up, mouse wheel, single-key input, and `SendKeys` now use `SendInput` internally.
- Deprecated `mouse_event` and `keybd_event` names are still available as compatibility wrappers.
- `SendInput` batches input events instead of sending them one by one.

### Human-like Input Simulation

The standard input APIs can opt into human-like timing and movement with
`humanLike=True`. This keeps the existing API surface while adding smoother
mouse paths, randomized click timing, randomized typing intervals, and more
natural wheel scrolling when explicitly requested.

```python
import uiautomation as auto

# Move with a cubic Bezier path by default.
auto.MoveTo(500, 300, humanLike=True, duration=0.8)

# Click with human-like movement, pre-click pause, and mouse-down hold time.
auto.Click(500, 300, humanLike=True, duration=0.8)
control.Click(humanLike=True, duration=0.8, jitter=4)

# Type with variable intervals. duration controls how long the mouse takes to
# reach the control before typing. errorRate is optional and defaults to 0.
control.SendKeys(
    "hello from uiautomation",
    humanLike=True,
    duration=0.8,
    intervalRange=(0.05, 0.18),
    errorRate=0.01,
)

# Scroll with non-uniform wheel intervals and a controlled mouse-arrival time.
control.WheelDown(wheelTimes=5, humanLike=True, duration=0.8, intervalRange=(0.1, 0.3))
```

`MoveTo()` accepts `curveFunc` for advanced callers that need a custom movement
curve. The function receives `(startX, startY, targetX, targetY, t)` and returns
`(x, y)` for the current progress value:

```python
def linear_curve(start_x, start_y, target_x, target_y, t):
    return (
        start_x + (target_x - start_x) * t,
        start_y + (target_y - start_y) * t,
    )

auto.MoveTo(500, 300, humanLike=True, duration=0.8, curveFunc=linear_curve)
```

Use `duration=seconds` when the mouse should take a fixed amount of time to
reach the target. Use `durationRange=(minSeconds, maxSeconds)` when the arrival
time should be randomized. `duration` takes priority when both are supplied.

`SafeClick(humanLike=True)` skips silent UIA invoke/post-message paths and uses
the physical mouse click path. Use these options only for normal desktop UI
automation where realistic input timing is desired; they are not intended for
bypassing access controls or verification challenges.

### DPI and Multi-Monitor Improvements

New helpers improve high-DPI and multi-monitor coordinate behavior:

```python
import uiautomation as auto
auto.SetDpiAwareness()
rect = auto.GetVirtualScreenRect()
inside = auto.IsPointInVirtualScreen(x, y)
```

`SetDpiAwareness()` prefers PerMonitorV2 awareness and automatically falls back to older Windows DPI APIs.

### Safer Clicks

Controls now support visibility and clickability checks:

```python
control.IsVisibleOnScreen()
control.IsClickable()
control.SafeClick()
auto.SafeClick(x, y)
```

`control.SafeClick()` now prefers UIA `InvokePattern` for center-click style calls. This is more reliable for buttons whose visual center is covered by another layer or whose physical clickable point is inaccurate. If `InvokePattern` is unavailable or fails, it falls back to the previous mouse-click path with `ScrollIntoView` and clickability/occlusion checks.

`auto.SafeClick(x, y)` is a coordinate-based safe click: it gets the control at `(x, y)`, tries silent UIA actions on the hit control and its ancestors, then tries a Win32 `PostMessage` click, and falls back to `auto.Click(x, y)` only when those silent attempts fail. `PostMessage` can only confirm that mouse messages were posted; some modern or hardware-accelerated apps may ignore them.

To force the physical mouse-click path:

```python
control.SafeClick(preferInvoke=False)
auto.SafeClick(x, y, useInvoke=False, useLegacy=False, usePostMessage=False)
```

### Fluent Relative Search

Controls can be filtered by relative position:

```python
import uiautomation as auto
window = auto.ControlFromHandle(handle) # handle为窗口句柄
save = window.ButtonControl(Name="Save").RightOf(cancel_button)
save = window.ButtonControl(Name="Save").right_of(cancel_button)
```

Available helpers:

- `LeftOf()` / `left_of()`
- `RightOf()` / `right_of()`
- `Above()` / `above()`
- `Below()` / `below()`
- `AddCompare()`

```python
def relative_position():
    # 先定位一个已知的参考控件（作为“锚点”）
    reference = auto.ButtonControl(Name="智能分流")
    # 然后使用相对位置查找目标 A.RightOf(B) 表示“A 在 B 的右边”
    target = auto.ButtonControl(Name="全局代理").RightOf(reference)
    print(target)
    # 或者写成链式：
    target1 = reference.LeftOf(auto.TextControl(Name="全局代理"))  # 反过来也行？
    # # 注意：通常的写法是：目标控件的条件 .RightOf(参考控件)
    # 目标（智能分流） 在 参照物（全局代理）的左侧
    print(target1)
    #目标（快速连接） 在 参照物（智能分流）的上方
    # target2 = auto.TextControl(RegexName="快速连接").Above(reference)
    # print(target2)
```

### Smart Waiting

Modern wait aliases are available:

```python
control.WaitUntilExists(timeout=10)
control.WaitUntilDisappear(timeout=5)

auto.WaitUntilExists(control, timeout=10)
auto.WaitUntilDisappear(control, timeout=5)
```

### UI Automation Event Listening

`EventHub` can listen to UI Automation events such as focus changes, window opened events, and property changes. Event delivery depends on COM message pumping; `EventHub(..., autoPump=True)` starts a background pump thread. Keep callbacks lightweight.

Typical use cases are places where event-driven waiting is cleaner than polling:

- Wait for a login, save, or export dialog to open before finding its controls.
- Wait for a button, menu item, or text box to become enabled before clicking or typing.
- Record focus changes while debugging or building a simple script recorder.

```python
import time
import uiautomation as auto
from uiautomation import uiautomation as auto_core

hub = auto.EventHub(auto_core._AutomationClient.instance().IUIAutomation)

def on_focus(sender):
    control = auto.Control.CreateControlFromElement(sender)
    print(control.ControlTypeName, control.Name)

with hub.listen_focus_changed(on_focus):
    time.sleep(10)
```

Property waits can avoid polling when the current value is not ready:

```python
value = auto.WaitForProperty(
    button,
    auto.PropertyId.IsEnabledProperty,
    lambda current: bool(current),
    timeout=10,
    hub=hub,
)
```

### Recursive FindAll and Tab Utilities

Windows with tab controls can be automated with `FindAll()` and tab helpers:

```python
tabs = window.FindAll(auto.ControlType.TabItemControl, maxDepth=10)
for tab in tabs:
    url = auto.GetTabUrl(tab, window=window)
    print(tab.Name, url)

current_tab = window.GetCurrentTab()
window.SwitchToTabByName("Settings")
window.SwitchToTabByUrl("example.com")
url = window.GetCurrentUrl()
tab_urls = window.GetAllTabUrls()
```

Module-level helpers are also available:

```python
tabs = auto.FindAll(window, auto.ControlType.TabItemControl)
tabs = auto.find_control_num(window, auto.ControlType.TabItemControl)
tab = auto.get_current_tab(window)
auto.switch_to_tab_by_name(window, "Settings")
auto.SwitchToTabByUrl(window, "example.com")
url = auto.get_current_url(window)
url = auto.GetTabUrl(tab, window=window)
tab_urls = auto.GetAllTabUrls(window)
```

`FindAll()` supports `maxDepth` to avoid walking extremely large UI trees indefinitely. Current-tab detection first uses `SelectionItemPattern.IsSelected`, then falls back to keyboard-focus properties. Tab switching prefers `SelectionItemPattern.Select()` and falls back to `Click()`. `SwitchToTabByUrl()` supports substring URL matching by default. `GetTabUrl()` and `GetAllTabUrls()` switch tabs to read the active address bar and then restore the originally selected tab when possible.

### Chromium Browser Facade

Version 0.0.7 adds `Browser`, a high-level facade for a caller-provided Chromium
window. It reuses the existing tab and URL helpers, locates localized address
bars, and waits for a navigation change followed by stable UIA state.

### Safe Top-Level Window Enumeration

Version 0.0.8 adds `GetTopLevelWindowHandles()` and `GetTopLevelControls()`.
They enumerate top-level windows through Win32 `EnumWindows` before optionally
converting each HWND to a UI Automation control. Prefer these helpers when
enumerating desktop windows instead of walking `GetRootControl().GetChildren()`;
individual UIA providers can still fail during `ControlFromHandle()`.

```python
handles = auto.GetTopLevelWindowHandles()
windows = auto.GetTopLevelControls()
```

### Non-UIA Windows

`NonUIAWindow` is a separate HWND-based facade for windows that do not expose
reliable UI Automation controls. Use `WindowControl` and other `Control`
classes for UIA-capable applications; use `NonUIAWindow` for window-level
automation, screenshots, template matching, OCR, and screen-coordinate input.

```python
window = auto.NonUIAWindow(
    title_keyword="My App",
    class_name="MyWindowClass",
)

window.activate()
window.click(120, 48)  # relative to the window's top-left corner
window.send_keys("hello")
window.screenshot("window.png")

match = window.find_image("save.png", confidence=0.9)
window.click_image("save.png", timeout=5)
```

Pass `hwnd` when it is already known; it takes priority over keywords. Without
an HWND, `title_keyword` and `class_name` each match by exact value or
substring. A lookup that matches zero or multiple windows raises `LookupError`.

`to_bitmap()` tries `PrintWindow` first and falls back to a Win32/GDI screen
capture when needed. Image matching is automatically limited to the current
window rectangle. `click_image()` validates the latest window bounds before
clicking the matched center.

`close()` sends `WM_CLOSE` by default, so an application can close its window
while keeping background processes alive. Pass `terminateProcess=True` to
force-stop the owning process; add `killProcessTree=True` to stop its child
processes too. Forced termination does not save unsaved application data.

```python
window.close()
window.close(terminateProcess=True, killProcessTree=True)

# Stop a known application root process and all of its descendants.
auto.TerminateProcessTree(root_process_id)
```

If an application destroys its HWND after `hide()` or `set_topmost()`, those
methods return `False` instead of reporting a successful state change.

OCR is optional:

```powershell
pip install "uiautomation-new[ocr]"
```

```python
match = window.find_text("OK", minScore=0.8, offscreen=True)
window.click_text("OK", minScore=0.8, offscreen=True)
```

If a window later exposes usable UIA controls, conversion is explicit and
optional:

```python
uia_window = window.to_uia_control()
if uia_window:
    uia_window.ButtonControl(Name="OK").Click()
```

```python
import uiautomation as auto

window = auto.WindowControl(
    ClassName="Chrome_WidgetWin_1",
    RegexName=".*Google Chrome",
)
browser = auto.Browser(window)

browser.navigate("https://example.com", timeout=30)
print(browser.get_current_url())
print(browser.get_current_tab().Name)

browser.select_tab("Example Domain")
browser.select_tab_by_url("example.com")
for tab in browser.get_all_tab_urls():
    print(tab["index"], tab["name"], tab["url"])
```

`Browser` currently targets Chromium windows such as Chrome and Edge. Pass the
window explicitly to avoid attaching to an unintended browser instance. Page
loading is inferred from URL, title, and document state; it is not a guarantee
that a web application has completed every background request. Renderer content
still requires the browser accessibility configuration described below.

P1 also provides factories that filter the matching Chromium window by process
name, plus browser-standard history commands:

```python
chrome = auto.Chrome(title="Example Domain")
edge = auto.Edge(title="Example Domain")

chrome.back()
chrome.forward()
chrome.reload()
document = chrome.get_current_document()
```

The factories raise `LookupError` when the requested executable is not running
or no window title matches. `get_current_document()` prefers a visible
`DocumentControl`; renderer content requires `--force-renderer-accessibility`.
When no browser history entry exists, `back()` and `forward()` return `False`
after the default one-second `no_change_timeout` rather than waiting for the
full navigation timeout. `reload()` waits for stable UIA state even when the
URL does not change; use `wait=False` when only issuing the shortcut matters.

The real browser integration test starts an isolated temporary profile and is
disabled by default:

```powershell
$env:UIAUTOMATION_RUN_BROWSER_INTEGRATION = "1"
$env:UIAUTOMATION_BROWSER = "chrome" # or "edge" or "firefox"
python tests\test_browser_integration.py
```

### Firefox Profile and Page Extraction

Firefox can use the same facade after locating its top-level window and passing
`FIREFOX_PROFILE`. Its address-bar profile supports the standard labels and
the variable search-engine label used by Firefox.

```python
firefox_window = auto.WindowControl(
    ClassName="MozillaWindowClass",
    SubName="Example Domain",
)
firefox = auto.Browser(firefox_window, profile=auto.FIREFOX_PROFILE)
```

Extract UIA content from the active document:

```python
links = browser.get_all_links()
for link in links:
    print(link.Name)

text = browser.get_all_text()
print(text)
```

`get_all_text()` prefers `TextPattern` and falls back to visible `TextControl`
names. Chromium may expose those controls through the window tree rather than
as direct document children; the facade filters that fallback to controls with
a `DocumentControl` ancestor. UIA text is not a DOM serialization and may omit
content that the browser accessibility provider does not expose.

### Browser Tabs and JavaScript Modes

Use browser-standard shortcuts to create or close tabs. `new_tab(url)` opens a
URL in the newly active tab. `close_tab()` closes the active tab by default,
closes one zero-based index, or closes every tab matching title and URL filters.

```python
browser.new_tab()
browser.new_tab("https://example.com")
browser.close_tab()
browser.close_tab(2)
browser.close_tab(
    "Example Domain",
    url="https://example.com/orders/42",
    exact=True,
)
```

For `close_tab()`, an integer `tab` is always treated as the tab index and
ignores `url`, so it closes only that tab. A non-empty string `tab` closes all
title matches; add a non-empty `url` to require both values. Pass `tab=""`
with a URL to close all URL matches. Matching tabs are closed in descending
index order so index changes after each close do not affect later matches.
Passing both `tab=""` and `url=""` raises `ValueError`.

For explicit page-side automation, the default JavaScript mode enters a
`javascript:` URL through the address bar:

```python
browser.execute_javascript("document.title = 'Ready'")
```

Use `method="console"` when the script must be issued through DevTools. It
focuses the Console prompt and types the script directly, avoiding DevTools
paste protection. If this call opens DevTools, it closes it after execution by
default; set `close_console=False` to leave it open. A Console that was already
open before the call is never toggled or closed.

```python
browser.execute_javascript(
    "document.title = 'Ready'",
    method="console",
    close_console=True,
)
```

Set `paste=True` to use the text clipboard instead. The facade restores the
prior text clipboard value before returning. Some DevTools sessions block
pasting until the user enters `allow pasting`; pass `allow_pasting=True` to
attempt that input first:

```python
browser.execute_javascript(
    "document.title = 'Ready'",
    method="console",
    paste=True,
    allow_pasting=True,
)
```

Chrome may intentionally reject an automated `allow pasting` entry as part of
its self-XSS protection. In that case, type the phrase once in the DevTools
console manually, then call the `paste=True` mode. Neither mode retrieves a
JavaScript return value or bypasses browser security policy. The caller is
responsible for the script's effects.

### pynput Hotkey Helper

```python
auto.Press_Hotkey("ctrl", "a")
auto.Press_Hotkey("backspace")
auto.Press_Hotkey("ctrl", "shift", "a")
auto.Press_Hotkey("shift", "f10")

edit.Press_Hotkey("ctrl", "a")
```

`pynput` is installed automatically with `uiautomation-new`.
All named `pynput` keys can be passed as lowercase strings, including
`f1` through `f24`, `print_screen`, `caps_lock`, and media keys.

### Screenshot, Highlight, and UI Tree Export

New debugging and reporting helpers:

```python
control.Screenshot("control.png")
control.Screenshot("control_offscreen.png", offscreen=True)
control.Highlight()

data = control.ToDict()
control.ExportTreeToJson("tree.json", maxDepth=5)
control.ExportTreeToMarkdown("tree.md", maxDepth=5)
```

`offscreen=True` uses Windows `PrintWindow` to capture native windows even when they are covered by other top-level windows. Some hardware-accelerated surfaces such as video, games, WebView, and parts of modern browsers may still return blank or stale content because the target application must support offscreen painting.

Module-level tree export helpers:

- `ControlToDict()`
- `ControlTreeToDict()`
- `ExportControlTreeToJson()`
- `ControlTreeToMarkdown()`
- `ExportControlTreeToMarkdown()`

### Practical Browser Automation Example

The following example shows how the newer helpers can be used together in a browser-like window:

```python
import uiautomation as auto

def get_browser_object(shop_name, class_name=None):
    # 获取对象
    doc_windows = find_windows_by_class_and_title(class_name, shop_name)
    if len(doc_windows) == 0:
        return False
    window = auto.ControlFromHandle(doc_windows[0])
    if window.Exists():
        print(f"成功获取窗口控制对象2: {window2}")
    return window

def get_all_window_controls():
    # 1. Safely enumerate visible top-level windows through Win32.
    top_windows = auto.GetTopLevelControls()
    print(f"共找到 {len(top_windows)} 个顶级窗口：\n")
    # 2. 遍历并打印每个窗口的信息
    for i, window in enumerate(top_windows):
        try:
            print(f"【窗口 {i + 1}】")
            print(f"  窗口标题: {window.Name}")
            print(f"  类名: {window.ClassName}")
            print(f"  句柄: {window.NativeWindowHandle}")
            print(f"  控件类型: {window.ControlType}")
            print(f"  是否可见: {window.Exists()}")
            print("-" * 50)
            print(window.GetChildren())
        except Exception as e:
            print(f"读取窗口失败: {e}")

auto.SetDpiAwareness()

window = auto.WindowControl(ClassName="Chrome_WidgetWin_1", RegexName=".*Google Chrome")

# Enumerate tabs and read their URLs.
tabs = window.FindAll(auto.ControlType.TabItemControl, maxDepth=10)
for tab in tabs:
    url = tab.GetTabUrl(window=window)
    print(tab.Name, url)

# Read all tab URLs in one call. This switches tabs and restores the original tab.
tab_urls = window.GetAllTabUrls()
for item in tab_urls:
    print(item["index"], item["name"], item["url"])

# Switch tabs by title or by URL substring.
window.SwitchToTabByName("PyPI")
window.SwitchToTabByUrl("pypi.org")

# Read the active tab URL from the browser address bar.
url = window.GetCurrentUrl()
print(url)

# Use pynput-backed hotkeys on a focused control.
window = auto.WindowControl(ClassName='Chrome_WidgetWin_1', RegexName='.*Google Chrome')
control = window.EditControl(RegexName='地址和搜索栏')
control.Press_Hotkey("ctrl", "a")
control.Press_Hotkey("backspace")
control.SendKeys('https://pypi.org/project/uiautomation-new/')
# control.Press_Hotkey("ctrl", "v")
control.Press_Hotkey("enter")

# Safely invoke a covered button; SafeClick prefers InvokePattern and falls back to mouse click.
window2 = get_browser_object('万达云')
# 控件隐藏也能点击到
control = window2.ButtonControl(RegexName='智能分流') #
print(control.IsVisibleOnScreen())
control.SafeClick()

# Capture a control even when another top-level window covers it.
address_bar.Screenshot("address_bar.png", offscreen=True)
address_bar.Highlight()

# Export UI tree data for debugging or reports.
window.ExportTreeToJson("tree.json", maxDepth=5)
window.ExportTreeToMarkdown("tree.md", maxDepth=5)

```

You can also start from a native window handle, which is useful when a window is easier to locate with Win32 APIs:

```python
import win32gui
import uiautomation as auto

def find_windows_by_class_and_title(class_name=None, title_keyword=""):
    handles = []

    def callback(hwnd, _):
        current_class = win32gui.GetClassName(hwnd)
        title = win32gui.GetWindowText(hwnd)
        if class_name:
            matched = current_class == class_name and title_keyword in title
        else:
            matched = title_keyword in title
        if matched:
            handles.append(hwnd)
        return True

    win32gui.EnumWindows(callback, 0)
    return handles

handles = find_windows_by_class_and_title("Chrome_WidgetWin_1", "Google Chrome")
if handles:
    window = auto.ControlFromHandle(handles[0])
    print(window.Name, window.ClassName, window.NativeWindowHandle)
```

### Image Template Matching

```python
match = auto.FindImageOnScreen("button.png", confidence=0.9)
match = auto.WaitImageAppear("button.png", timeout=10)
auto.ClickImage("button.png", timeout=10)

# The template can also be encoded image bytes.
with open("button.png", "rb") as f:
    image_bytes = f.read()
match = auto.FindImageOnScreen(image_bytes, confidence=0.9)

# A captured Bitmap can be converted to PNG bytes directly.
root = auto.GetRootControl()
bitmap = root.ToBitmap(100, 200, 500, 300)
if bitmap:
    with bitmap:
        png_bytes = bitmap.Bytes
        # Use bitmap.ToBytes('jpg') or bitmap.ToBytes('BGRA') for other formats.

# DPI/resolution-tolerant multi-scale matching.
match = auto.FindImageOnScreen(
    "button.png",
    confidence=0.8,
    multiScale=True,
    maxScaleDiff=0.3,
    scaleStep=0.05,
)
auto.ClickImage("button.png", timeout=10, multiScale=True)

# Reuse robust matching settings across multiple operations.
matcher = auto.RobustTemplateMatch(threshold=0.7, maxScaleDiff=0.3)
matcher.click_by_template("button.png", timeout=10)


def image_click():
    path = r'C:\Users\YHCX\Desktop\旧\ScreenShot_2026-07-27_165832_374.png'
    match_result = auto.FindImageOnScreen(path, confidence=0.85)
    print(match_result)
    
    # 1. 解包数据
    x, y, w, h, confidence = match_result

    # 2. 计算中心点
    center_x = x + w // 2  # 780
    center_y = y + h // 2  # 161
    
    # 3. 移动鼠标
    # 方法 A: 如果你的 auto 库有 MoveTo 方法 (根据你之前的代码风格推测)
    auto.MoveTo(center_x, center_y)
    
    # 4. 移动鼠标到坐标点进行点击
    auto.Click(center_x, center_y)

    # 5. 静默点击这个坐标
    auto.SafeClick(center_x, center_y)

    # 6. 传入图片路径 -> 找到图片所在坐标 -> 进行点击
    auto.ClickImage(path)
```

Multi-scale matching searches around the current Windows DPI scale and also tests the
original template size. It returns screen coordinates correctly for restricted regions
and virtual desktops. This is useful for custom-rendered UI that does not expose reliable
UIAutomation controls. OpenCV and NumPy are installed automatically with the package.

### RapidOCR Text Position Clicks

OCR helpers are useful for UIA-invisible text, self-drawn controls, web pages, Canvas, and image-like buttons. Install the OCR extra when needed:

```powershell
pip install "uiautomation-new[ocr]"
```

Create a reusable RapidOCR instance. `params` are initialization parameters for
`RapidOCR(params=...)`; they are merged with the library defaults, which use
ONNXRuntime for detection, classification, and recognition:

```python
ocr = auto.CreateRapidOCR(
    params={
        "Global.text_score": 0.8,
        "Global.log_level": "warning",
        "Rec.lang_type": "en",
    },
)
```

Call `rapidOCR_img()` directly when the raw RapidOCR `result_json` is needed.
Its `params` argument configures engine creation, while keyword arguments are
passed to the recognition call:

```python
result_json = auto.rapidOCR_img(
    "control.png",
    params={"Global.text_score": 0.8},
    use_cls=False,
    text_score=0.8,
)
print(result_json)
# [{"box": [[10, 20], [120, 20], [120, 50], [10, 50]],
#   "txt": "Login", "score": 0.998}]
```

Recognize normalized text positions from an image file:

```python
positions = auto.OCRImageTextPositions(
    "control.png",
    text="Login",
    minScore=0.8,
    ocr=ocr,
    predictArgs={"use_cls": False, "text_score": 0.8},
)

for item in positions:
    print(item["text"], item["score"], item["box"], item["screen_center"])
```

One-step OCR text click on a control:

```python

window = auto.WindowControl(ClassName="Chrome_WidgetWin_1", RegexName=".*Google Chrome")

match = auto.OCRClickText("登录", window, minScore=0.8, offscreen=True)
print(match["text"], match["screen_center"]) if match else print("not found")

# Equivalent control method.
match = window.OCRClickText("登录", minScore=0.8, offscreen=True)
```

For tuning or reuse:

```python
def show_window(handle):
    """ cmdShow 值及效果
    SW_HIDE     0   隐藏窗口（最常用，让程序在后台运行不显示界面）
    SW_SHOW     5   显示窗口（如果之前被隐藏了，就恢复显示）
    SW_MINIMIZE 6   最小化窗口到任务栏
    SW_MAXIMIZE 3   最大化窗口（全屏）
    SW_RESTORE  9   还原窗口（从最小化或最大化恢复到之前的大小）
    :return:
    """
    # 展示最初的桌面
    # auto.ShowDesktop()
    # 显示窗口的状态
    # auto.ShowWindow(handle, cmdShow)

def text_click():
    # 使用文本进行点击
    window = auto.WindowControl(ClassName='Chrome_WidgetWin_1', RegexName='.*Google Chrome')
    control = window.DocumentControl(Name='搜索 - Microsoft 必应')
    match = auto.OCRClickText(
        "国际版",
        control,
        minScore=0.8,
        # 如果控件/窗口被其他顶层窗口遮挡
        offscreen=True,
        ocrArgs={
            "Global.text_score": 0.8,
            "Rec.lang_type": "ch",
        },
        # RapidOCR 本次识别参数
        predictArgs={
            "use_cls": False,
            "text_score": 0.8,
        },
        # SafeClick 开启由Click进行兜底点击
        safeClickArgs={
            "fallbackToClick": True,
        },
    )
    print(match)
```

`OCRClickText()` screenshots the control through `Screenshot()` / `ToBitmap()`, runs RapidOCR, matches text, converts OCR image coordinates to screen coordinates, and clicks with `SafeClick()`. `center` is the OCR center inside the screenshot image; `screen_center` is `center` plus the screenshot's actual desktop offset, so it can be used for Windows screen clicks. `ocrArgs={...}` are passed to `RapidOCR(params=...)`, or create and reuse an OCR instance with `CreateRapidOCR(params=...)`. `predictArgs={...}` are passed to the RapidOCR recognition call, for example `use_cls`, `use_det`, `use_rec`, `text_score`, `box_thresh`, and `unclip_ratio`. OCR results are normalized to dictionaries with `text`, `score`, `box`, `center`, `screen_box`, and `screen_center`.

## Publishing Notes

This distribution is Windows-focused and includes native DLL assets. Build and check before uploading:

```bash
python -m pip install -U build twine
python -m build
python -m twine check dist/*
python -m twine upload dist/*
```

Do not upload old `*-any.whl` files if the package contains Windows DLLs. Use Windows platform wheels and the source distribution.

---

# Original uiautomation module documentation

:cn:[中文版介绍](https://github.com/yinkaisheng/Python-UIAutomation-for-Windows/blob/master/readme_cn.md)

Do not use 3.7.6 and 3.8.1; comtypes doesn't work in these two versions. Install an earlier or the latest version.
https://github.com/enthought/comtypes/issues/202


This module is for [UIAutomation](https://docs.microsoft.com/en-us/windows/win32/winauto/ui-automation-specification) on Windows (Windows XP with SP3, Windows Vista, Windows 7, and Windows 8/8.1/10/11).
It supports UIAutomation for applications that implemented UIAutomation Provider, such as MFC, Windows Form, WPF, Modern UI (Metro UI), Qt (partly), Firefox (**version<=56 or >=60**), Chrome, and Electron-based apps (require **--force-renderer-accessibility** command line parameter).

I developed it in my spare time and for my personal use.

uiautomation is shared under the Apache License 2.0.  
This means that the code can be freely copied and distributed, and costs nothing to use.

uiautomation1.x supports py2, py3 and doesn't depend on any third-party packages.

uiautomation2.0+ only supports py3 and depends on comtypes and typing (Python3.5+ built-in).  
uiautomation2.0+ is not backward compatible with earlier versions. See [API changes](https://github.com/yinkaisheng/Python-UIAutomation-for-Windows/blob/master/API%20changes.txt).

You can install uiautomation with `pip install uiautomation`. After installation, an automation.py script that calls uiautomation will be in 'C:\PythonXX\Scripts\'.
You can use this script to traverse UI controls.

Run 'C:\PythonXX\Scripts\automation.py -h' for help.  
Run demos\automation_calculator.py to see a simple demo.
Run demos\human_like_input_demo.py to see `humanLike=True` input timing and movement.

On Windows 8/8.1, to automate a Metro App, the app must be in the foreground. If a Metro App was switched to the background, uiautomation can't fetch its controls' information.

By the way, you should run Python as **administrator**. Otherwise uiautomation may fail to enumerate controls or get controls' information on Windows 7 or higher.

[Requirements:](https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomation)

Microsoft UIAutomation Minimum supported client:
Windows 7, Windows Vista with SP2 and Platform Update for Windows Vista, Windows XP with SP3 and Platform Update for Windows Vista [desktop apps only]

Microsoft UIAutomation Minimum supported server:
Windows Server 2008 R2, Windows Server 2008 with SP2 and Platform Update for Windows Server 2008, Windows Server 2003 with SP2 and Platform Update for Windows Server 2008 [desktop apps only]

C++ dll source code: [UIAutomationClient](https://github.com/yinkaisheng/UIAutomationClient)

---

How to use uiautomation?
Run '**automation.py -h**'
![help](images/uiautomation-h.png)

Understand the arguments of automation.py, and try the following examples:  
**automation.py -t 0 -n**, print current active window's controls, show full name  
**automation.py -r -d 1 -t 0**, print top-level windows through Win32 `EnumWindows`
**automation.py -r -u -d 1 -t 0**, use the original UI Automation Desktop tree

![top level windows](images/automation_toplevels.png)

automation.py prints the properties of controls and the patterns they support. 
You use controls and patterns to retrieve information about controls and interact with them.

A control may support some patterns or conditionally support some patterns according to its control type.

![patterns](images/control_pattern.png)

Refer to [Control Pattern Mapping for UI Automation Clients](https://docs.microsoft.com/en-us/windows/win32/winauto/uiauto-controlpatternmapping) for the complete control pattern table.


uiautomation searches controls from the control tree based on the controls' properties you supply.

Suppose the control tree is  

root(Name='Desktop', Depth=0)  
　　window1(Depth=1)  
　　　　control1-001(Depth=2)  
　　　　control1-...(Depth=2)  
　　　　...  
　　　　control1-100(Depth=2)  
　　window2(Name='window2', Depth=1)  
　　　　control2-1(Depth=2)  
　　　　　　control2-1-001(Depth=3)  
　　　　　　control2-1-...(Depth=3)  
　　　　　　...  
　　　　　　control2-1-100(Depth=3)  
　　　　control2-2(Depth=2)  
　　　　control2-3(Depth=2)  
　　　　control2-4(Name='2-4', Depth=2)  
　　　　　　editcontrol(Name='myedit1', Depth=3)  
　　　　　　**editcontrol(Name='myedit2', Depth=3)**  

If you want to find the EditControl whose name is 'myedit2' and type 'hi',  
you can write the following code:

```python
uiautomation.EditControl(searchDepth=3, Name='myedit2').SendKeys('hi')
```

But this code runs slowly because there are more than 200 controls before myedit2 in the control tree.  
uiautomation has to traverse more than 200 controls before finding myedit2 if searching from the root with a search depth of 3.  
A better approach is:

```python
window2 = uiautomation.WindowControl(searchDepth=1, Name='window2') # search 2 times
sub = window2.Control(searchDepth=1, Name='2-4')    # search 4 times
edit = sub.EditControl(searchDepth=1, Name='myedit2')   # search 2 times
edit.SendKeys('hi')
```

This code runs faster than the former approach.  
You can also combine the four lines of code into one line.  

```python
uiautomation.WindowControl(searchDepth=1, Name='window2').Control(searchDepth=1, Name='2-4').EditControl(searchDepth=1, Name='myedit2').SendKeys('hi')
```

Now let's take notepad.exe as an example.  
Launch notepad.exe and run automation.py -t 3, then switch to Notepad and wait for 5 seconds  

automation.py will print the controls of Notepad and save them to @AutomationLog.txt:  

ControlType: PaneControl    ClassName: #32769    Name: 桌面    Depth: 0    **(Desktop window, the root control)**  
　　ControlType: WindowControl    ClassName: Notepad    Depth: 1    **(Top level window)**  
　　　　ControlType: EditControl    ClassName: Edit    Depth: 2  
　　　　　　ControlType: ScrollBarControl    ClassName:     Depth: 3  
　　　　　　　　ControlType: ButtonControl    ClassName:     Depth: 4  
　　　　　　　　ControlType: ButtonControl    ClassName:     Depth: 4  
　　　　　　ControlType: ThumbControl    ClassName:     Depth: 3  
　　　　ControlType: TitleBarControl    ClassName:     Depth: 2  
　　　　　　ControlType: MenuBarControl    ClassName:     Depth: 3  
　　　　　　　　ControlType: MenuItemControl    ClassName:     Depth: 4  
　　　　　　ControlType: ButtonControl    ClassName:     Name: 最小化    Depth: 3    **(Minimize Button)**  
　　　　　　ControlType: ButtonControl    ClassName:     Name: 最大化    Depth: 3    **(Maximize Button)**  
　　　　　　ControlType: ButtonControl    ClassName:     Name: 关闭    Depth: 3    **(Close Button)**  
...  

Run the following code

```python
# -*- coding: utf-8 -*-
# this script only works with Win32 notepad.exe
# if your notepad.exe is the Windows Store version in Windows 11, you need to uninstall it.
import subprocess
import uiautomation as auto

def test():
    print(auto.GetRootControl())
    subprocess.Popen('notepad.exe', shell=True)
    # you should find the top level window first, then find children from the top level window
    notepadWindow = auto.WindowControl(searchDepth=1, ClassName='Notepad')
    if not notepadWindow.Exists(3, 1):
        print('Can not find Notepad window')
        exit(0)
    print(notepadWindow)
    notepadWindow.SetTopmost(True)
    # find the first EditControl in notepadWindow
    edit = notepadWindow.EditControl()
    # usually you don't need to catch exceptions
    # but if you encounter a COMError exception, put it in a try block
    try:
        # use value pattern to get or set value
        edit.GetValuePattern().SetValue('Hello')  # or edit.GetPattern(auto.PatternId.ValuePattern)
    except auto.comtypes.COMError as ex:
        # maybe you aren't running Python as administrator
        # or the control doesn't have an implementation for the pattern method (there is no workaround for this)
        pass
    edit.Click() # this step is optional, but some edits need it
    edit.SendKeys('{Ctrl}{End}{Enter}World')
    print('current text:', edit.GetValuePattern().Value)
    notepadWindow.CaptureToImage('notepad.png')
    notepadWindow.MenuBarControl(searchDepth=1).CaptureToImage('notepad_menubar.png')

    # generate an animated gif
    bitmap = notepadWindow.ToBitmap(x=0, y=0, width=160, height=160)
    side = int(bitmap.Width * 1.42)
    gifBmp = auto.Bitmap(side, side)
    gifBmp.Clear(0xFFFF_FFFF) # set bitmap background color to white
    gifBmp.Paste(x=(side-bitmap.Width)//2, y=(side-bitmap.Height)//2, bitmap=bitmap)
    gifFrameCount = 20
    bmps = [gifBmp.RotateWithSameSize(gifBmp.Width//2, gifBmp.Height//2, i*360/gifFrameCount) for i in range(0, gifFrameCount)]
    auto.GIF.ToGifFile('notepad_part.gif', bitmaps=bmps, delays=[100]*gifFrameCount)

    # find the first TitleBarControl in notepadWindow,
    # then find the second ButtonControl in TitleBarControl, which is the Maximize button
    maximizeButton = notepadWindow.TitleBarControl().ButtonControl(foundIndex=2)
    maximizeButton.Click(waitTime=2)
    maximizeButton.Click()
    # find the first button in notepadWindow whose Name is '关闭' or 'Close', the close button
    # the relative depth from Close button to Notepad window is 2
    notepadWindow.ButtonControl(searchDepth=2, Compare=lambda c, d: c.Name in ['Close', '关闭']).Click()
    # then notepad will pop up a window asking whether to save, press Alt+N to discard
    notepadWindow.WindowControl(searchDepth=1).CaptureToImage('notepad_save.png')
    auto.SendKeys('{Alt}n')

if __name__ == '__main__':
    test()
```

The above code automates notepad.exe and generates a GIF file.

![Gif](images/notepad_part.gif)

auto.GetRootControl() returns the root control (the Desktop window)  
auto.WindowControl(searchDepth=1, ClassName='Notepad') creates a WindowControl, the parameters specify how to search the control  
The following parameters can be used:  
searchFromControl = None,   
searchDepth = 0xFFFFFFFF,   
searchInterval = SEARCH_INTERVAL,   
foundIndex = 1  
Name  
SubName  
RegexName  
ClassName  
AutomationId  
ControlType  
Depth  
Compare  

See Control.\_\_init\_\_ for the comments on the parameters.  
See scripts in folder **demos** for more examples.  

Control.Element returns the low level COM object [IUIAutomationElement](https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationelement),
Almost all methods and properties of Control are implemented via IUIAutomationElement COM API and Win32 API.
when calling a control's method or property that indirectly calls Control.Element and Control.Element is None, 
uiautomation starts searching the control by the properties you supply.
uiautomation will raise a LookupError exception if it can't find the control within uiautomation.TIME_OUT_SECOND (default 10 seconds).
Control.Element will have a valid value if uiautomation finds the control successfully.
You can use Control.Exists(maxSearchSeconds, searchIntervalSeconds) to check whether a control exists, this function doesn't raise any exceptions.
Call Control.Refind or Control.Exists to make Control.Element invalid again and uiautomation will start a new search.  

For example:  
```python
#!python3
# -*- coding:utf-8 -*-
# this script only works with Win32 notepad.exe
# if your notepad.exe is the Windows Store version in Windows 11, you need to uninstall it.
import subprocess
import uiautomation as auto
auto.uiautomation.SetGlobalSearchTimeout(15)  # set new timeout 15


def main():
    subprocess.Popen('notepad.exe', shell=True)
    window = auto.WindowControl(searchDepth=1, ClassName='Notepad')
    # or use Compare for custom search
    # window = auto.WindowControl(searchDepth=1, ClassName='Notepad', Compare=lambda control, depth: control.ProcessId==100)
    edit = window.EditControl()
    # when calling SendKeys, uiautomation starts searching the window and edit controls in 15 seconds
    # because SendKeys indirectly calls Control.Element and Control.Element is None
    # if the window and edit controls don't exist within 15 seconds, a LookupError exception will be raised
    try:
        edit.SendKeys('first notepad')
    except LookupError as ex:
        print("The first notepad doesn't exist in 15 seconds")
        return
    # the second call to SendKeys doesn't trigger a search; the previous call makes sure that Control.Element is valid
    edit.SendKeys('{Ctrl}a{Del}')
    window.GetWindowPattern().Close()  # close the first Notepad, the window and edit controls become invalid even though their Elements have values

    subprocess.Popen('notepad.exe')  # run second Notepad
    window.Refind()  # need to re-find the window, trigger a new search
    edit.Refind()  # need to re-find the edit, trigger a new search
    edit.SendKeys('second notepad')
    edit.SendKeys('{Ctrl}a{Del}')
    window.GetWindowPattern().Close()  # close the second Notepad, window and edit become invalid again

    subprocess.Popen('notepad.exe')  # run third Notepad
    if window.Exists(3, 1): # trigger a new search
        if edit.Exists(3):  # trigger a new search
            edit.SendKeys('third notepad')  # edit.Exists makes sure that edit.Element has a valid value now
            edit.SendKeys('{Ctrl}a{Del}')
        window.GetWindowPattern().Close()
    else:
        print("The third notepad doesn't exist in 3 seconds")


if __name__ == '__main__':
    main()
```
---

**If automation.py can't print the controls you see.
Maybe the controls were built by DirectUI (or CustomControl), not Microsoft UI Frameworks.
In order to support UIAutomation, a UI Framework must implement [UI Automation Provider](https://docs.microsoft.com/en-us/windows/win32/winauto/uiauto-providersoverview).**

A Microsoft UI Automation provider is a software object that exposes an element of an application's UI so that accessibility client applications can retrieve information about the element and invoke its functionality. In general, each control or other distinct element in a UI has a provider.

Microsoft includes a provider for each of the standard controls that are supplied with Microsoft Win32, Windows Forms, and Windows Presentation Foundation (WPF). This means that the standard controls are automatically exposed to UI Automation clients; you do not need to implement any accessibility interfaces for the standard controls.

If your application includes any custom controls, you need to implement UI Automation providers for those controls to make them accessible to accessibility client applications. You also need to implement providers for any third-party controls that do not include a provider. You implement a provider by implementing UI Automation provider interfaces and control pattern interfaces.

---

Another UI tool, [Inspect.exe](https://docs.microsoft.com/en-us/windows/win32/winauto/inspect-objects), supplied by Microsoft can also be used to traverse the UI elements. It has a UI interface whereas my script shows UI elements in the terminal.
However, I find that my script is more convenient in some cases.

![Inspect](https://docs.microsoft.com/en-us/windows/desktop/WinAuto/images/inspect.png)

---

Some screenshots:

Batch rename PDF bookmarks
![bookmark](images/rename_pdf_bookmark.gif)


Microsoft Word        
![Word](images/word.png)


Wireshark 3.0 (Qt 5.12)
![Wireshark](images/wireshark3.0.gif)


GitHub Desktop (Electron App)
![GitHubDesktop](images/github_desktop.png)


Pretty-print directory
![PrettyPrint](images/pretty_print_dir.png)


Donate:
![微信](images/yks-wx.png) ![支付宝](images/yks-zfb.png)
