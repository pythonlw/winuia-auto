# -*- coding: utf-8 -*-
"""Native HWND automation for windows that do not expose UI Automation controls."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Pattern, Union
import time
from . import winuia as auto


_WM_CLOSE = 0x0010
_TitlePattern = Union[str, Pattern[str]]


class NonUIAWindow:
    """专门用于控制非 UIA 窗口的封装类（强绑定 HWND + Rect 限制）。"""

    def __init__(self, hwnd: Optional[int] = None,
                 title_keyword: Optional[str] = None,
                 class_name: Optional[str] = None):
        """
        绑定 HWND；未提供 HWND 时按窗口标题或类名查找。

        HWND 的优先级高于关键词。关键词匹配规则为完全相等或包含；
        多个窗口匹配时抛出 LookupError，避免误绑定。
        """
        self.title_keyword = self._normalize_keyword(title_keyword, 'title_keyword')
        self.class_name = self._normalize_keyword(class_name, 'class_name')
        self.window = None
        self.rect = None
        self.left = self.top = self.right = self.bottom = 0
        self.width = self.height = 0

        if hwnd is None:
            if self.title_keyword is None and self.class_name is None:
                raise ValueError('Provide hwnd, title_keyword, or class_name.')
            hwnd = self._find_hwnd(self.title_keyword, self.class_name)
            if hwnd is None:
                raise LookupError('No window matched title_keyword={!r}, class_name={!r}.'.format(
                        self.title_keyword, self.class_name))
        if not isinstance(hwnd, int) or hwnd <= 0 or not auto.IsWindow(hwnd):
            raise ValueError('Invalid window handle: {!r}'.format(hwnd))
        self.hwnd = hwnd
        self._update_rect()

    def __repr__(self) -> str:
        return '{}(hwnd={})'.format(type(self).__name__, self.hwnd)

    @staticmethod
    def _normalize_keyword(value: Optional[str], name: str) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise TypeError('{} must be a string or None.'.format(name))
        value = value.strip()
        return value or None

    @classmethod
    def _find_hwnd(cls, title_keyword: Optional[str],
                   class_name: Optional[str] = None) -> Optional[int]:
        """按标题关键词和类名查找唯一的可见顶层窗口句柄。"""
        handles = []
        for info in auto.GetAllTopLevelWindowInfos(visibleOnly=False):
            currentTitle = info['title']
            currentClass = info['className']
            if class_name is not None and class_name not in currentClass:
                continue
            if title_keyword is not None and not (
                    currentTitle == title_keyword or title_keyword in currentTitle):
                continue
            handles.append(info['hwnd'])
        if not handles:
            return None
        if len(handles) > 1:
            raise LookupError('Multiple windows matched title_keyword/class_name.')
        return handles[0]

    @classmethod
    def from_handle(cls, hwnd: int) -> 'NonUIAWindow':
        """通过 HWND 创建窗口对象，并验证窗口仍然存在。"""
        try:
            return cls(hwnd)
        except RuntimeError as ex:
            raise ValueError('hwnd is not a valid window handle: {}'.format(hwnd)) from ex

    @classmethod
    def find_all(cls, title: Optional[str] = None,
                 regexTitle: Optional[_TitlePattern] = None,
                 className: Optional[str] = None,
                 processId: Optional[int] = None,
                 visibleOnly: bool = True,
                 includeOwned: bool = True) -> List['NonUIAWindow']:
        """
        Find all top-level native windows matching the supplied metadata.

        ``title`` and ``className`` are exact matches. ``regexTitle`` uses
        ``re.search`` and can be a pattern string or compiled regular expression.
        """
        if regexTitle is not None and title is not None:
            raise ValueError('title and regexTitle cannot be used together.')

        titlePattern = re.compile(regexTitle) if isinstance(regexTitle, str) else regexTitle
        windows = []
        for info in auto.GetAllTopLevelWindowInfos(
                visibleOnly=visibleOnly, includeOwned=includeOwned):
            if title is not None and info['title'] != title:
                continue
            if titlePattern is not None and not titlePattern.search(info['title']):
                continue
            if className is not None and info['className'] != className:
                continue
            if processId is not None and info['processId'] != processId:
                continue
            windows.append(cls(info['hwnd']))
        return windows

    @classmethod
    def find_one(cls, title: Optional[str] = None,
                 regexTitle: Optional[_TitlePattern] = None,
                 className: Optional[str] = None,
                 processId: Optional[int] = None,
                 visibleOnly: bool = True,
                 includeOwned: bool = True) -> 'NonUIAWindow':
        """Find exactly one native window or raise ``LookupError``."""
        windows = cls.find_all(
            title=title,
            regexTitle=regexTitle,
            className=className,
            processId=processId,
            visibleOnly=visibleOnly,
            includeOwned=includeOwned,
        )
        if not windows:
            raise LookupError('No window matched the supplied selector.')
        if len(windows) > 1:
            raise LookupError('Multiple windows matched the supplied selector.')
        return windows[0]

    def exists(self) -> bool:
        """判断窗口句柄是否仍然有效。"""
        return auto.IsWindow(self.hwnd)

    def get_title(self) -> str:
        """获取当前窗口标题。"""
        return auto.GetWindowText(self.hwnd)

    def get_class_name(self) -> str:
        """获取当前窗口类名。"""
        return auto.GetWindowClassName(self.hwnd)

    def get_process_id(self) -> int:
        """获取窗口所属进程 ID。"""
        return auto.GetWindowProcessId(self.hwnd)

    def get_rect(self):
        """获取并更新窗口矩形（屏幕坐标）。"""
        return self._update_rect()

    def _update_rect(self):
        """更新窗口矩形（屏幕坐标）。"""
        rect = auto.GetWindowRect(self.hwnd)
        self.rect = rect
        if rect is None:
            self.left = self.top = self.right = self.bottom = 0
            self.width = self.height = 0
            return None
        self.left = rect.left
        self.top = rect.top
        self.right = rect.right
        self.bottom = rect.bottom
        self.width = rect.width()
        self.height = rect.height()
        return rect

    def to_uia_control(self):
        """
        按需转换为 UIA Control。

        非 UIA 窗口可能没有可用 provider，因此仅在调用时尝试转换；
        成功后缓存到 self.window，失败返回 None。
        """
        if self.window is not None:
            return self.window
        try:
            self.window = auto.ControlFromHandle(self.hwnd)
        except Exception:
            return None
        return self.window

    def is_visible(self) -> bool:
        """判断窗口是否可见。"""
        return auto.IsWindowVisible(self.hwnd)

    def is_minimized(self) -> bool:
        """判断窗口是否最小化。"""
        return auto.IsIconic(self.hwnd)

    def is_maximized(self) -> bool:
        """判断窗口是否最大化。"""
        return auto.IsZoomed(self.hwnd)

    def _ensure_window_management_permission(self) -> None:
        """确认当前进程有权限管理目标窗口。"""
        canManage = auto.CanManageNativeWindow(self.hwnd)
        if canManage is False:
            raise PermissionError(
                'Target window runs with higher integrity. '
                'Run this Python process as administrator.'
            )

    def activate(self, waitTime: float = auto.OPERATION_WAIT_TIME) -> bool:
        """激活窗口（恢复最小化 + 前置）。"""
        result = auto.ActivateNativeWindow(self.hwnd, waitTime)
        self._update_rect()
        return result

    def show(self) -> bool:
        """显示窗口。"""
        self._ensure_window_management_permission()
        auto.ShowWindow(self.hwnd, auto.SW.Show)
        self._update_rect()
        return self.exists() and self.is_visible()

    def hide(self) -> bool:
        """隐藏窗口。"""
        self._ensure_window_management_permission()
        auto.ShowWindow(self.hwnd, auto.SW.Hide)
        self._update_rect()
        return self.exists() and not self.is_visible()

    def restore(self) -> bool:
        """还原窗口（从最大化或最小化恢复）。"""
        self._ensure_window_management_permission()
        auto.ShowWindow(self.hwnd, auto.SW.Restore)
        self._update_rect()
        return self.exists() and self.is_visible()

    def minimize(self) -> bool:
        """最小化窗口。"""
        self._ensure_window_management_permission()
        auto.ShowWindow(self.hwnd, auto.SW.Minimize)
        self._update_rect()
        return self.exists() and self.is_minimized()

    def maximize(self) -> bool:
        """最大化窗口。"""
        self._ensure_window_management_permission()
        auto.ShowWindow(self.hwnd, auto.SW.Maximize)
        self._update_rect()
        return self.exists() and self.is_maximized()

    def move_resize(self, x: int, y: int, width: int, height: int,
                    repaint: bool = True) -> bool:
        """移动并调整窗口大小。"""
        self._ensure_window_management_permission()
        result = auto.MoveWindow(self.hwnd, x, y, width, height, int(repaint))
        self._update_rect()
        return bool(result and self.exists())

    def set_topmost(self, isTopmost: bool) -> bool:
        """设置/取消窗口置顶。"""
        self._ensure_window_management_permission()
        result = auto.SetWindowTopmost(self.hwnd, isTopmost)
        self._update_rect()
        return bool(result and self.exists())

    def close(self, terminateProcess: bool = False, killProcessTree: bool = False, waitTime: float = auto.OPERATION_WAIT_TIME) -> bool:
        """
        关闭窗口。terminateProcess=True 时先礼貌请求关闭，
        等待 waitTime 秒仍未退出才强制结束进程。
        """
        if killProcessTree and not terminateProcess:
            raise ValueError('killProcessTree requires terminateProcess=True.')
        self._ensure_window_management_permission()
        processId = self.get_process_id() if terminateProcess else 0
        closeRequested = auto.PostMessage(self.hwnd, _WM_CLOSE, 0, 0)
        if not terminateProcess:
            return closeRequested

        deadline = time.monotonic() + max(0.0, waitTime)
        while time.monotonic() < deadline and self.exists():
            time.sleep(0.05)
        if not self.exists():
            return True  # 已优雅退出
        if not processId:
            return False
        if killProcessTree:
            return auto.TerminateProcessTree(processId) > 0
        return auto.TerminateProcess(processId)

    def click(self, x: int, y: int, waitTime: float = auto.OPERATION_WAIT_TIME,
              activate: bool = True, **clickKwargs) -> None:
        """点击窗口内相对坐标点。clickKwargs 透传给 auto.Click。"""
        if activate:
            self.activate(waitTime=0)
        rect = self._require_rect()
        if x < 0 or y < 0 or x >= rect.width() or y >= rect.height():
            raise ValueError('Relative click point is outside the window bounds.')
        auto.Click(rect.left + x, rect.top + y, waitTime, **clickKwargs)

    def click_screen(self, x: int, y: int, waitTime: float = auto.OPERATION_WAIT_TIME, activate: bool = True) -> None:
        """点击窗口范围内的屏幕绝对坐标点。"""
        if activate:
            self.activate(waitTime=0)
        rect = self._require_rect()
        if x < rect.left or y < rect.top or x >= rect.right or y >= rect.bottom:
            raise ValueError('Screen click point is outside the window bounds.')
        auto.Click(x, y, waitTime)

    def click_ratio(self, ratioX: float = 0.5, ratioY: float = 0.5, waitTime: float = auto.OPERATION_WAIT_TIME, activate: bool = True) -> None:
        """按窗口宽高比例点击，比例范围为 0.0 到 1.0。"""
        if not 0 <= ratioX <= 1 or not 0 <= ratioY <= 1:
            raise ValueError('Click ratios must be between 0.0 and 1.0.')
        rect = self._require_rect()
        x = int((rect.width() - 1) * ratioX)
        y = int((rect.height() - 1) * ratioY)
        self.click(x, y, waitTime=waitTime, activate=activate)

    def send_key(self, text: str, interval: float = 0.01, waitTime: float = auto.OPERATION_WAIT_TIME,
                 charMode: bool = True, **kwargs: Any) -> None:
        """激活窗口后输入文本。"""
        self.activate(waitTime=0)
        auto.SendKey(
            text,
            interval=interval,
            waitTime=waitTime,
            charMode=charMode,
            **kwargs
        )

    def press_hotkey(self, *keys: Any, waitTime: float = auto.OPERATION_WAIT_TIME) -> None:
        """激活窗口后按下组合键。"""
        self.activate(waitTime=waitTime)
        auto.Press_Hotkey(*keys)

    def to_bitmap(self, offscreen: bool = True, fallbackToScreen: bool = True, fullContent: bool = True):
        """截取当前窗口内容，返回 Bitmap。"""
        self._update_rect()
        return auto.CaptureWindowToBitmap(
            self.hwnd,
            offscreen=offscreen,
            fallbackToScreen=fallbackToScreen,
            fullContent=fullContent,
        )

    def screenshot(self, savePath: str, offscreen: bool = True, fallbackToScreen: bool = True, fullContent: bool = True) -> bool:
        """截取当前窗口内容并保存为图片文件。"""
        bitmap = self.to_bitmap(offscreen=offscreen, fallbackToScreen=fallbackToScreen, fullContent=fullContent)
        if not bitmap:
            return False
        with bitmap:
            return bitmap.ToFile(savePath)

    def find_image(self, imagePath: Any, confidence: float = 0.9, grayscale: bool = True, multiScale: bool = False,
                   maxScaleDiff: float = 0.3, scaleStep: float = 0.05, scaleFactor: Optional[float] = None):
        """在窗口范围内查找图片。"""
        return auto.FindImageOnScreen(imagePath, confidence=confidence, region=self._image_region(),
            grayscale=grayscale, multiScale=multiScale, maxScaleDiff=maxScaleDiff, scaleStep=scaleStep,
            scaleFactor=scaleFactor)

    def wait_image(self, imagePath: Any, timeout: float = auto.TIME_OUT_SECOND, interval: float = auto.SEARCH_INTERVAL,
                   confidence: float = 0.9, grayscale: bool = True, multiScale: bool = False, maxScaleDiff: float = 0.3,
                   scaleStep: float = 0.05, scaleFactor: Optional[float] = None):
        """等待窗口范围内出现图片（每次轮询重新读取窗口区域）。"""
        deadline = time.monotonic() + timeout
        while True:
            match = auto.FindImageOnScreen(imagePath, confidence=confidence,
                region=self._image_region(),
                grayscale=grayscale, multiScale=multiScale,
                maxScaleDiff=maxScaleDiff, scaleStep=scaleStep,
                scaleFactor=scaleFactor,
            )
            if match:
                return match
            remain = deadline - time.monotonic()
            if remain <= 0:
                return None
            time.sleep(min(remain, interval))

    def click_image(self, imagePath: Any,
                    timeout: float = auto.TIME_OUT_SECOND,
                    interval: float = auto.SEARCH_INTERVAL,
                    confidence: float = 0.9, grayscale: bool = True,
                    waitTime: float = auto.OPERATION_WAIT_TIME,
                    multiScale: bool = False, maxScaleDiff: float = 0.3,
                    scaleStep: float = 0.05,
                    scaleFactor: Optional[float] = None,
                    activate: bool = True) -> bool:
        """在窗口内找到图片并点击中心点。"""
        match = self.wait_image(
            imagePath,
            timeout=timeout,
            interval=interval,
            confidence=confidence,
            grayscale=grayscale,
            multiScale=multiScale,
            maxScaleDiff=maxScaleDiff,
            scaleStep=scaleStep,
            scaleFactor=scaleFactor,
        )
        if not match:
            return False
        left, top, width, height, _score = match
        self.click_screen(
            left + width // 2,
            top + height // 2,
            waitTime=waitTime,
            activate=activate,
        )
        return True

    def ocr_text_positions(self, text: Optional[str] = None,
                           exact: bool = False, regex: bool = False,
                           ignoreCase: bool = False, minScore: float = 0.0,
                           offscreen: bool = True,
                           fallbackToScreen: bool = True,
                           fullContent: bool = True, ocr: Any = None,
                           ocrArgs: Optional[Dict[str, Any]] = None,
                           predictArgs: Optional[Dict[str, Any]] = None):
        """识别窗口截图中的文字，返回屏幕坐标结果。"""
        rect = self._require_rect()
        bitmap = self.to_bitmap(
            offscreen=offscreen,
            fallbackToScreen=fallbackToScreen,
            fullContent=fullContent,
        )
        if not bitmap:
            return []
        with bitmap:
            return auto.OCRBitmapTextPositions(
                bitmap,
                text=text,
                exact=exact,
                regex=regex,
                ignoreCase=ignoreCase,
                minScore=minScore,
                offset=(rect.left, rect.top),
                ocr=ocr,
                ocrArgs=ocrArgs,
                predictArgs=predictArgs,
            )

    def find_text(self, text: str, exact: bool = False, regex: bool = False,
                  ignoreCase: bool = False, minScore: float = 0.0,
                  offscreen: bool = True, fallbackToScreen: bool = True,
                  fullContent: bool = True, ocr: Any = None,
                  ocrArgs: Optional[Dict[str, Any]] = None,
                  predictArgs: Optional[Dict[str, Any]] = None):
        """查找窗口中的第一条 OCR 文字结果。"""
        matches = self.ocr_text_positions(
            text,
            exact=exact,
            regex=regex,
            ignoreCase=ignoreCase,
            minScore=minScore,
            offscreen=offscreen,
            fallbackToScreen=fallbackToScreen,
            fullContent=fullContent,
            ocr=ocr,
            ocrArgs=ocrArgs,
            predictArgs=predictArgs,
        )
        return matches if matches else None

    def click_text(self, text: str, exact: bool = False, regex: bool = False,
                   ignoreCase: bool = False, minScore: float = 0.0,
                   index: int = 1, waitTime: float = auto.OPERATION_WAIT_TIME,
                   activate: bool = True, offscreen: bool = True,
                   fallbackToScreen: bool = True, fullContent: bool = True,
                   ocr: Any = None, ocrArgs: Optional[Dict[str, Any]] = None,
                   predictArgs: Optional[Dict[str, Any]] = None) -> bool:
        """在窗口内查找 OCR 文字并点击中心点。"""
        matches = self.ocr_text_positions(
            text,
            exact=exact,
            regex=regex,
            ignoreCase=ignoreCase,
            minScore=minScore,
            offscreen=offscreen,
            fallbackToScreen=fallbackToScreen,
            fullContent=fullContent,
            ocr=ocr,
            ocrArgs=ocrArgs,
            predictArgs=predictArgs,
        )
        if index <= 0 or index > len(matches):
            return False
        centerX, centerY = matches[index - 1]['screen_center']
        self.click_screen(centerX, centerY, waitTime=waitTime, activate=activate)
        return True

    def _require_rect(self):
        rect = self.get_rect()
        if rect is None or rect.width() <= 0 or rect.height() <= 0:
            raise LookupError('Could not read a valid rectangle for this window.')
        return rect

    def _image_region(self):
        rect = self._require_rect()
        return rect.left, rect.top, rect.width(), rect.height()
